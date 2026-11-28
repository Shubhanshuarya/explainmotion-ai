import asyncio
import base64
from types import SimpleNamespace

from app.core.config import settings
from app.providers.demo_provider import DemoProvider
from app.services import result_store
from app.services.scene_video_service import SceneVideoService, VideoPrompt, clip_seconds_for


class FakeLLM:
    client = None

    def __init__(self):
        self.seen = None

    async def generate_structured(self, *, instructions, input_text, output_model):
        self.seen = input_text
        return VideoPrompt(prompt="A detailed shot of the presenter teaching.")


class FakeGenerator:
    def __init__(self):
        self.calls = []

    def _generate_clip(self, client, storyboard, scene, dest, prompt=None, seconds=None, reference_images=None, resolution=None):
        self.calls.append((prompt, seconds, reference_images, resolution))
        dest.write_bytes(b"MP4")
        return dest


def _board(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "results_dir", tmp_path / "results")
    monkeypatch.setattr(settings, "video_asset_dir", tmp_path / "generated_videos")
    board = asyncio.run(DemoProvider().generate("Explain gravity to a child", "Child", 30))
    board.resultId = result_store.create_result("Explain gravity", "Child", 30, board.title)
    board.presenter = "Milo, a cheerful cartoon fox in a yellow raincoat."
    board.setting = "A bright playroom."
    board.teachingLevel = "Age 6: tiny words."
    return board


def test_one_clip_with_presenter_script_and_matching_length(tmp_path, monkeypatch):
    board = _board(tmp_path, monkeypatch)
    scene = board.scenes[0]
    scene.narration = "Hi friends! When I let go of this ball, it falls down. That pull is called gravity, and it pulls everything."
    llm, gen = FakeLLM(), FakeGenerator()
    made = asyncio.run(SceneVideoService(llm=llm, generator=gen).generate_scene(board, scene, "draft"))
    video = made["path"]

    assert video.read_bytes() == b"MP4" and video.parent.name == "videos"
    prompt, seconds, refs, resolution = gen.calls[0]
    assert resolution == "360p" and refs is None  # draft quality; no client, so no reference image
    assert seconds == clip_seconds_for(scene) and 3 <= seconds <= 15
    assert scene.narration in prompt and "exactly these words" in prompt
    assert "Milo" in llm.seen and "Age 6" in llm.seen and "A bright playroom" in llm.seen
    assert (video.parent / f"{video.stem}.prompt.txt").is_file()
    assert result_store.load_result(board.resultId)["videos"][scene.id].endswith(".mp4")
    copy = settings.video_asset_dir / board.resultId / f"{scene.id}.mp4"
    assert copy.read_bytes() == b"MP4"  # also archived in generated_videos
    assert not list(video.parent.glob("*.tmp.mp4"))


def test_reference_image_and_speech_check(tmp_path, monkeypatch):
    board = _board(tmp_path, monkeypatch)
    scene = board.scenes[0]
    scene.narration = "When I let go of this ball it falls down."

    class Images:
        async def generate(self, **kwargs):
            assert "Milo" in kwargs["prompt"]
            return SimpleNamespace(data=[SimpleNamespace(b64_json=base64.b64encode(b"PNG").decode())])

    class Transcriptions:
        async def create(self, **kwargs):
            return SimpleNamespace(text="When I let go of this ball it falls down")

    llm = FakeLLM()
    llm.client = SimpleNamespace(images=Images(), audio=SimpleNamespace(transcriptions=Transcriptions()))
    gen = FakeGenerator()
    made = asyncio.run(SceneVideoService(llm=llm, generator=gen).generate_scene(board, scene, "final"))

    assert made["reference"].read_bytes() == b"PNG"
    assert gen.calls[0][2] == [made["reference"]] and gen.calls[0][3] is None
    assert "REFERENCE IMAGE" in gen.calls[0][0]
    assert made["speech"]["match"] >= 0.95


def test_clip_length_scales_with_script():
    class S:
        narrationAudio = None
        videoScript = None
        narration = "word " * 5

    short = clip_seconds_for(S)
    S.narration = "word " * 30
    assert clip_seconds_for(S) > short


def test_video_for_unsaved_lesson_gets_a_result_folder(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app
    from app.services import scene_video_service as svc

    monkeypatch.setattr(settings, "results_dir", tmp_path / "results")
    monkeypatch.setattr(settings, "video_asset_dir", tmp_path / "generated_videos")
    gen = FakeGenerator()
    monkeypatch.setattr(svc, "OpenAIJsonLLM", lambda *a, **k: FakeLLM())
    monkeypatch.setattr("app.services.gemini_video_generator.GeminiVideoGenerator", lambda *a, **k: gen)
    board = asyncio.run(DemoProvider().generate("Explain gravity to a child", "Child", 30))
    board.resultId = None  # lesson created before the library existed
    payload = {"storyboard": board.model_dump(mode="json"), "sceneId": board.scenes[0].id, "quality": "draft"}
    data = TestClient(app).post("/api/scenes/video/generate", json=payload).json()

    assert data["resultId"] and data["videoUrl"].startswith(f"/results/{data['resultId']}/videos/")
    assert result_store.load_result(data["resultId"])["videos"][board.scenes[0].id]


def test_ai_video_uses_the_short_script_so_it_fits_one_clip():
    from app.services.scene_video_service import MAX_CLIP_WORDS, video_script

    long_narration = "Spoons scoop soup. " * 3 + "Forks poke food so you can lift it up to your mouth safely. " * 4  # ~60 words
    class S:
        narrationAudio = None
        narration = long_narration
        videoScript = None

    trimmed = video_script(S)
    assert len(trimmed.split()) <= MAX_CLIP_WORDS and trimmed.endswith(".") and long_narration.startswith(trimmed)  # whole sentences
    assert clip_seconds_for(S) <= 15
    S.videoScript = "A spoon scoops. A fork pokes. Try both!"
    assert video_script(S) == "A spoon scoops. A fork pokes. Try both!"  # the dedicated short script wins


from media_helpers import HAS_FFMPEG, make_clip  # noqa: E402
import pytest  # noqa: E402


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg is only used here to make and verify test clips")
def test_scene_videos_are_joined_in_scene_order_for_free(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app
    from app.services.mp4_merge import validate_mp4

    monkeypatch.setattr(settings, "results_dir", tmp_path / "results")
    monkeypatch.setattr(settings, "video_asset_dir", tmp_path / "generated_videos")
    rid = result_store.create_result("x", "Child", 30, "Joined")
    client = TestClient(app)
    ids = ["scene-1", "scene-2", "scene-3"]

    # nothing is joined until EVERY scene has a video
    for done, scene_id in enumerate(ids):
        response = client.post(f"/api/results/{rid}/scene-videos/merge", json={"sceneIds": ids})
        assert response.status_code == 409 and "Missing" in response.json()["detail"]
        assert scene_id in response.json()["detail"]
        make_clip(result_store.video_path(rid, scene_id), 1 + done * 0.5, "red", 300 + 100 * done)

    data = client.post(f"/api/results/{rid}/scene-videos/merge", json={"sceneIds": ids}).json()
    assert data["sceneCount"] == 3 and abs(data["seconds"] - 4.5) < 0.1 and data["url"].endswith("/merged/scenes-merged.mp4")
    merged = settings.results_dir / rid / "merged" / "scenes-merged.mp4"
    assert abs(validate_mp4(merged)["duration"] - 4.5) < 0.1
    assert (settings.video_asset_dir / rid / "scenes-merged.mp4").is_file()
    loaded = result_store.load_result(rid)
    assert loaded["sceneMerged"] == data["url"] and sorted(loaded["videos"]) == ids  # the joined file is not mistaken for a scene


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg is only used here to make and verify test clips")
def test_scenes_made_at_different_quality_give_a_clear_message(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app

    monkeypatch.setattr(settings, "results_dir", tmp_path / "results")
    monkeypatch.setattr(settings, "video_asset_dir", tmp_path / "generated_videos")
    rid = result_store.create_result("x", "Child", 30, "Mixed")
    make_clip(result_store.video_path(rid, "scene-1"), 1, size="320x180")
    make_clip(result_store.video_path(rid, "scene-2"), 1, size="640x360")  # e.g. a final-quality clip among drafts
    response = TestClient(app).post(f"/api/results/{rid}/scene-videos/merge", json={"sceneIds": ["scene-1", "scene-2"]})
    assert response.status_code == 409 and "different quality" in response.json()["detail"]
    assert not (settings.results_dir / rid / "merged" / "scenes-merged.mp4").exists()
    assert TestClient(app).post("/api/results/nope/scene-videos/merge", json={"sceneIds": ["a"]}).status_code == 404


def test_regenerating_a_scene_removes_the_out_of_date_joined_video(tmp_path, monkeypatch):
    board = _board(tmp_path, monkeypatch)
    merged = result_store.merged_scenes_path(board.resultId)
    merged.write_bytes(b"old joined video")
    asyncio.run(SceneVideoService(llm=FakeLLM(), generator=FakeGenerator()).generate_scene(board, board.scenes[0], "draft"))
    assert not merged.exists()
    assert result_store.load_result(board.resultId)["sceneMerged"] is None
