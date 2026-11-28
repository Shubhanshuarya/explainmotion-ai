import hashlib
from pathlib import Path

from app.core.config import settings
from app.schemas.storyboard import Scene, VisualLayer


class SceneDecompositionService:
    def decompose(self, scene: Scene) -> Scene:
        updated = scene.model_copy(deep=True)
        settings.visual_asset_dir.mkdir(parents=True, exist_ok=True)
        if updated.foregroundLayers:
            for index, layer in enumerate(updated.foregroundLayers):
                if layer.asset:
                    continue
                digest = hashlib.sha256(
                    f"{updated.id}\0{layer.id}\0{index}".encode("utf-8")
                ).hexdigest()[:20]
                svg_name = f"layer_{digest}.svg"
                svg_path = settings.visual_asset_dir / svg_name
                svg_path.write_text(
                    '<svg xmlns="http://www.w3.org/2000/svg" width="300" height="180">'
                    '<rect width="300" height="180" rx="24" fill="#173e34" fill-opacity=".84" '
                    'stroke="#c5f29e" stroke-width="3"/></svg>',
                    encoding="utf-8",
                )
                layer.asset = f"/assets/{svg_name}"
            updated.decompositionStatus = "ready"
            return updated
        layers: list[VisualLayer] = []
        for index, element in enumerate(updated.elements):
            position = element.position
            digest = hashlib.sha256(
                f"{updated.id}\0{element.id}\0{element.label}".encode("utf-8")
            ).hexdigest()[:20]
            svg_name = f"layer_{digest}.svg"
            svg_path = settings.visual_asset_dir / svg_name
            label = element.label.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            svg = (
                '<svg xmlns="http://www.w3.org/2000/svg" width="300" height="180" '
                'viewBox="0 0 300 180">'
                '<rect x="20" y="20" width="260" height="140" rx="18" '
                'fill="#173e34" fill-opacity=".84" stroke="#c5f29e" stroke-width="3"/>'
                f'<text x="150" y="96" text-anchor="middle" fill="#eff9e9" '
                f'font-family="sans-serif" font-size="24">{label}</text></svg>'
            )
            svg_path.write_text(svg, encoding="utf-8")
            layers.append(
                VisualLayer(
                    id=f"decomposed-{element.id}",
                    asset=f"/assets/{svg_name}",
                    type="svg",
                    zIndex=index + 2,
                    position=position,
                    animations=list(element.animations),
                )
            )
        updated.foregroundLayers = layers
        updated.decompositionStatus = "ready" if layers else "fallback"
        return updated
