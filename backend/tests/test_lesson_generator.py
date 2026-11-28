import asyncio
import json

from app.schemas.storyboard import Lesson, Outline
from app.services.agent_orchestrator import ExplainMotionAgentOrchestrator
from app.services.lesson_storyboard_generator import LessonStoryboardGenerator
from app.services.lesson_generator import SceneContent, duration_for_narration


class FakeLLM:
    async def generate_structured(self, *, instructions, input_text, output_model):
        if output_model is Outline:
            return Outline(
                title="Newton's Laws",
                flowType="data-flow",
                scenes=[
                    {"id": "x", "title": "Why things move", "goal": "hook", "template": "hook"},
                    {"id": "y", "title": "Push a ball", "goal": "second law", "template": "stage"},
                    {"id": "z", "title": "Recap", "goal": "summary", "template": "recap"},
                ],
            )
        ctx = json.loads(input_text)
        tpl = ctx["thisScene"]["template"]
        lesson = {"template": tpl, "headline": "Why does a ball roll?"}
        if tpl == "stage":
            lesson["actors"] = [{"id": "a1", "label": "Ball", "emoji": "⚽", "keyframes": [{"t": 0, "x": 20, "y": 60}, {"t": 1, "x": 80, "y": 60}]}]
            lesson["arrows"] = [{"id": "r1", "actorId": "a1", "dx": 1, "dy": 0, "label": "Push", "start": 0.1, "end": 0.6}]
        return SceneContent(
            narration="A push makes the ball roll faster and faster across the floor.",
            videoScript="A push makes the ball roll faster.",
            lesson=Lesson(**lesson, explain="More push means more speed.", example="Kicking a football harder."),
        )


def test_outline_then_storyboard_pipeline():
    provider = LessonStoryboardGenerator(FakeLLM())
    outline = asyncio.run(provider.generate_outline("Newton", "Child", 45))
    assert [s.id for s in outline.scenes] == ["scene-1", "scene-2", "scene-3"]
    state = asyncio.run(ExplainMotionAgentOrchestrator(provider).run("Explain Newton's laws", "Child", 45, outline=outline))
    board = state["storyboard"]
    assert [s.lesson.template for s in board.scenes] == ["hook", "stage", "recap"]
    assert all(5 <= s.duration <= 10 for s in board.scenes)
    assert board.scenes[1].lesson.arrows[0].actorId == "a1"
    assert board.scenes[1].videoScript == "A push makes the ball roll faster."
    assert board.scenes[1].lesson.explain and board.scenes[1].lesson.example


def test_duration_bounds():
    assert duration_for_narration("hi") == 5
    assert duration_for_narration("word " * 100) == 40 and duration_for_narration("word " * 60) == 26


def test_api_outline_generate_and_library(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app.api import storyboards
    from app.core.config import settings
    from app.main import app

    monkeypatch.setattr(settings, "results_dir", tmp_path / "results")
    provider = LessonStoryboardGenerator(FakeLLM())
    monkeypatch.setattr(storyboards, "get_provider", lambda: provider)
    client = TestClient(app)

    outline = client.post("/api/storyboards/outline", json={"sourceText": "Explain Newton's laws", "audience": "Child", "duration": 45}).json()
    assert outline["resultId"]
    board = client.post(
        "/api/storyboards/generate",
        json={"sourceText": "Explain Newton's laws of motion", "audience": "Child", "duration": 45, "outline": outline},
    ).json()
    assert board["resultId"] == outline["resultId"]

    listing = client.get("/api/results").json()
    assert listing[0]["id"] == board["resultId"] and listing[0]["sceneCount"] == 3
    loaded = client.get(f"/api/results/{board['resultId']}").json()
    assert loaded["storyboard"]["scenes"][1]["lesson"]["template"] == "stage"
    assert loaded["outline"]["title"] == "Newton's Laws"

    board["title"] = "Edited"
    assert client.put(f"/api/results/{board['resultId']}/storyboard", json=board).json() == {"saved": True}
    assert client.get(f"/api/results/{board['resultId']}").json()["storyboard"]["title"] == "Edited"
    assert client.delete(f"/api/results/{board['resultId']}").json() == {"deleted": True}
    assert client.get("/api/results").json() == []


def test_lesson_fields_put_beside_the_lesson_are_repaired_not_rejected():
    """Seen with the real model: explain/example/takeaway/formula at the top level instead of inside `lesson`."""
    from app.services.lesson_generator import SceneContent

    raw = {
        "narration": "A push makes the ball roll.",
        "videoScript": "A push makes the ball roll.",
        "lesson": {"template": "stage", "headline": "Watch the ball"},
        "explain": "More push means more speed.",
        "example": "Kicking a football harder.",
        "takeaway": "Force changes motion.",
        "formula": None,
        "somethingNew": "ignored, not an error",
    }
    content = SceneContent.model_validate(raw)
    assert content.lesson.explain == "More push means more speed." and content.lesson.example and content.lesson.takeaway
    assert content.lesson.formula is None
    # values already inside `lesson` win over stray top-level copies
    raw["lesson"]["explain"] = "Inside wins."
    assert SceneContent.model_validate(raw).lesson.explain == "Inside wins."


def test_a_scene_that_fails_twice_gets_one_more_full_try():
    from app.providers.openai_llm import OpenAIInvalidStructuredOutputError

    class Flaky(FakeLLM):
        def __init__(self):
            super().__init__()
            self.failures = 1

        async def generate_structured(self, *, instructions, input_text, output_model):
            if output_model.__name__ == "SceneContent" and self.failures:
                self.failures -= 1
                raise OpenAIInvalidStructuredOutputError("bad shape")
            return await super().generate_structured(instructions=instructions, input_text=input_text, output_model=output_model)

    provider = LessonStoryboardGenerator(Flaky())
    outline = asyncio.run(provider.generate_outline("Newton", "Child", 45))
    board = asyncio.run(provider.generate("Explain Newton's laws", "Child", 45, outline=outline))
    assert len(board.scenes) == 3  # the one failure did not sink the whole lesson
