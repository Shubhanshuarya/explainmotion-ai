import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse

from app.core.config import settings
from app.schemas.storyboard import Storyboard


class ExportNotAvailableError(RuntimeError):
    pass


class ExportRenderer:
    def render(self, storyboard: Storyboard, format: str) -> tuple[bytes, str]:
        if format not in ("mp4", "gif"):
            raise ValueError("Export format must be mp4 or gif")

        frontend_dir = Path(__file__).resolve().parents[3] / "frontend"
        render_script = frontend_dir / "scripts" / "render-storyboard.mjs"
        node = shutil.which("node")
        if not node or not render_script.is_file():
            raise ExportNotAvailableError(
                "Remotion export requires Node.js and the frontend dependencies. "
                "Install frontend dependencies and restart the backend."
            )

        ffmpeg = self._find_ffmpeg() if format == "gif" else None
        if format == "gif" and not ffmpeg:
            raise ExportNotAvailableError(
                "GIF export requires FFmpeg. Install FFmpeg and restart the backend."
            )

        with tempfile.TemporaryDirectory(prefix="explainmotion-remotion-") as directory:
            work = Path(directory)
            public_dir = work / "public"
            assets_dir = public_dir / "assets"
            assets_dir.mkdir(parents=True)
            render_assets: dict[str, str] = {}
            self._stage_assets(storyboard, assets_dir, render_assets)

            input_path = work / "storyboard.json"
            input_path.write_text(
                json.dumps(
                    {
                        "storyboard": storyboard.model_dump(mode="json"),
                        "renderAssets": render_assets,
                        "includeAudio": True,
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            mp4_output = work / "explainmotion.mp4"
            bundle_cache_dir = frontend_dir / "node_modules" / ".cache" / "explainmotion-remotion"
            command = [
                node,
                str(render_script),
                str(input_path),
                str(mp4_output),
                str(public_dir),
                str(bundle_cache_dir),
            ]
            try:
                completed = subprocess.run(
                    command,
                    cwd=frontend_dir,
                    check=False,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    timeout=600,
                )
            except subprocess.TimeoutExpired as exc:
                raise ExportNotAvailableError(
                    "Remotion export exceeded the 10-minute render limit."
                ) from exc

            if completed.returncode != 0 or not mp4_output.is_file():
                detail = completed.stderr.decode("utf-8", errors="replace")
                if not detail:
                    detail = completed.stdout.decode("utf-8", errors="replace")
                if len(detail) > 2400:
                    detail = f"{detail[:1200]} ... {detail[-1200:]}"
                raise ExportNotAvailableError(
                    f"Remotion could not render the storyboard. "
                    f"{detail or 'Unknown render error.'}"
                )

            if format == "mp4":
                output = mp4_output
            else:
                output = work / "explainmotion.gif"
                completed = subprocess.run(
                    [
                        ffmpeg,
                        "-y",
                        "-i",
                        str(mp4_output),
                        "-vf",
                        "fps=12,scale=720:-1:flags=lanczos,split[s0][s1];"
                        "[s0]palettegen[p];[s1][p]paletteuse",
                        str(output),
                    ],
                    check=False,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                    timeout=180,
                )
                if completed.returncode != 0 or not output.is_file():
                    detail = completed.stderr.decode("utf-8", errors="replace")[-500:]
                    raise ExportNotAvailableError(
                        f"FFmpeg could not create the GIF. "
                        f"{detail or 'Unknown encoder error.'}"
                    )

            content = output.read_bytes()

        media_type = "video/mp4" if format == "mp4" else "image/gif"
        return content, media_type

    @staticmethod
    def _safe_asset_id(asset_id: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", asset_id):
            raise ValueError("Storyboard contains an invalid asset ID")
        return asset_id

    def _stage_assets(
        self,
        storyboard: Storyboard,
        destination: Path,
        render_assets: dict[str, str],
    ) -> None:
        for scene in storyboard.scenes:
            if scene.videoAssetUrl:
                filename = PurePosixPath(urlparse(scene.videoAssetUrl).path).name
                if re.fullmatch(r"omni_[0-9a-f]{32}\.mp4", filename):
                    self._copy_if_present(
                        settings.visual_asset_dir / filename,
                        destination / filename,
                        f"video:{scene.id}",
                        render_assets,
                    )
            if scene.visualAsset:
                asset_id = self._safe_asset_id(scene.visualAsset.assetId)
                self._copy_if_present(
                    settings.visual_asset_dir / f"{asset_id}.png",
                    destination / f"{asset_id}.png",
                    f"image:{asset_id}",
                    render_assets,
                )

            for layer in scene.foregroundLayers:
                if not layer.asset:
                    continue
                filename = PurePosixPath(urlparse(layer.asset).path).name
                if not re.fullmatch(r"[A-Za-z0-9_.-]+", filename):
                    continue
                self._copy_if_present(
                    settings.visual_asset_dir / filename,
                    destination / filename,
                    f"layer:{scene.id}:{layer.id}",
                    render_assets,
                )

            for element in scene.elements:
                if not element.assetUrl:
                    continue
                filename = PurePosixPath(urlparse(element.assetUrl).path).name
                if not re.fullmatch(r"element_[0-9a-f]{32}\.(?:png|jpg|webp)", filename):
                    continue
                self._copy_if_present(
                    settings.visual_asset_dir / filename,
                    destination / filename,
                    f"element:{scene.id}:{element.id}",
                    render_assets,
                )

            audio = scene.narrationAudio
            if audio and audio.generationStatus == "ready" and audio.assetId:
                asset_id = self._safe_asset_id(audio.assetId)
                self._copy_if_present(
                    settings.narration_asset_dir / f"{asset_id}.wav",
                    destination / f"{asset_id}.wav",
                    f"audio:{asset_id}",
                    render_assets,
                )

    @staticmethod
    def _copy_if_present(
        source: Path,
        destination: Path,
        key: str,
        render_assets: dict[str, str],
    ) -> None:
        if not source.is_file():
            return
        shutil.copyfile(source, destination)
        render_assets[key] = f"assets/{destination.name}"

    @staticmethod
    def _find_ffmpeg() -> str | None:
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg:
            return ffmpeg
        package_root = Path.home() / "AppData" / "Local" / "Microsoft" / "WinGet" / "Packages"
        candidates = package_root.glob("Gyan.FFmpeg_*") if package_root.exists() else []
        for package in candidates:
            candidate = next(package.glob("**/bin/ffmpeg.exe"), None)
            if candidate:
                return str(candidate)
        return None
