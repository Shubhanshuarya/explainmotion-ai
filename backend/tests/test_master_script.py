import asyncio
import json

from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.providers.demo_provider import DemoProvider
from app.services import result_store
from app.services.master_script import Bible, generate_master_script
from app.services.scene_video_service import SceneVideoService, VideoPrompt


class FakeLLM:
    def __init__(self):
        self.contexts = []

    async def generate_structured(self, *, instructions, input_text, output_model):
        if output_model is Bible:
            return Bible(overview="Two sentences. Here.", continuity="Milo the fox, yellow raincoat, playroom.", bible="BIBLE " * 50)
        self.contexts.append(json.loads(input_text))
        return VideoPrompt(prompt="[0-3s] Milo waves at the camera.")


def test_script_covers_all_scenes_and_uses_bible(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "results_dir", tmp_path / "results")
    board = asyncio.run(DemoProvider().generate("Explain gravity to a child", "Child", 30))
    llm = FakeLLM()
    script = asyncio.run(generate_master_script(board, llm))
    assert len(script.scenes) == len(board.scenes)
    assert [s.spokenScript for s in script.scenes] == [s.narration.strip() for s in board.scenes]
    assert all(c["productionBible"].startswith("BIBLE") and "Milo" in c["continuityRules"] for c in llm.contexts)


def test_endpoints_save_edit_and_video_uses_saved_prompt(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "results_dir", tmp_path / "results")
    from app.providers import openai_json_llm

    monkeypatch.setattr(openai_json_llm, "OpenAIJsonLLM", lambda *a, **k: FakeLLM())
    board = asyncio.run(DemoProvider().generate("Explain gravity to a child", "Child", 30))
    board.resultId = result_store.create_result("Explain gravity", "Child", 30, board.title)
    client = TestClient(app)

    data = client.post(f"/api/results/{board.resultId}/script/generate", json={"storyboard": board.model_dump(mode="json")}).json()
    assert data["continuity"].startswith("Milo") and len(data["scenes"]) == len(board.scenes)
    folder = settings.results_dir / board.resultId
    assert (folder / "script.json").is_file() and (folder / "script.md").read_text().startswith("# ")

    data["scenes"][0]["visualPrompt"] = "[0-3s] EDITED BY USER"
    assert client.put(f"/api/results/{board.resultId}/script", json=data).json() == {"saved": True}
    assert client.get(f"/api/results/{board.resultId}").json()["script"]["scenes"][0]["visualPrompt"].endswith("EDITED BY USER")

    saved = SceneVideoService._saved_prompt(board, board.scenes[0])
    assert saved.startswith("Milo") and saved.endswith("EDITED BY USER")
    assert SceneVideoService._saved_prompt(board, board.scenes[1]).endswith("Milo waves at the camera.")
