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


# ---- the video keeps the length the user asked for -------------------------------------------------------------

def test_scene_count_and_word_budget_follow_the_requested_length():
    from app.services.lesson_generator import narration_budget, suggested_scene_count

    assert [suggested_scene_count(s) for s in (10, 30, 60, 90, 120, 180)] == [2, 2, 3, 4, 6, 9]
    ten = narration_budget(10, 2)  # a 10-second video: two scenes of about 4 s of speech each
    assert ten["targetSeconds"] == 4 and ten["max"] <= 12
    ninety = narration_budget(90, 4)  # a 90-second video: four scenes of about 21 s each
    assert ninety["targetSeconds"] == 22 and 40 <= ninety["max"] <= 55
    assert narration_budget(60, 1)["max"] > narration_budget(60, 3)["max"]  # fewer scenes -> more room per scene


class WordyLLM(FakeLLM):
    """A model that ignores the word limit and always writes a long narration."""

    def __init__(self, obey_on_retry: bool = False):
        super().__init__()
        self.obey_on_retry, self.scene_calls, self.seen = obey_on_retry, 0, []

    async def generate_structured(self, *, instructions, input_text, output_model):
        if output_model.__name__ != "SceneContent":
            return await super().generate_structured(instructions=instructions, input_text=input_text, output_model=output_model)
        ctx = json.loads(input_text)
        self.seen.append(ctx)
        self.scene_calls += 1
        words = ctx["narrationWords"]["max"] if self.obey_on_retry and "problem" in ctx else 80
        narration = " ".join(["Gravity pulls everything down."] * 40).split()[:words]
        return SceneContent(
            narration=" ".join(narration), videoScript=" ".join(narration[:30]),
            lesson=Lesson(template=ctx["thisScene"]["template"], headline="Why things fall"),
        )


def test_a_ten_second_video_is_about_ten_seconds_even_if_the_model_writes_too_much():
    provider = LessonStoryboardGenerator(WordyLLM())
    outline = asyncio.run(provider.generate_outline("Gravity", "Child", 10))
    board = asyncio.run(provider.generate("Explain gravity to a child", "Child", 10, outline=outline))
    from app.services.lesson_generator import narration_budget

    limit = narration_budget(10, len(board.scenes))["max"]
    assert all(len(s.narration.split()) <= limit for s in board.scenes)  # trimmed to the budget, never 80 words
    assert all(len((s.videoScript or "").split()) <= min(32, limit) for s in board.scenes)
    assert board.totalDuration <= 10 + len(board.scenes)  # at most about a second of player padding per scene


def test_the_model_gets_the_limit_and_one_chance_to_obey_before_it_is_trimmed():
    llm = WordyLLM(obey_on_retry=True)
    provider = LessonStoryboardGenerator(llm)
    outline = asyncio.run(provider.generate_outline("Gravity", "Child", 30))
    asyncio.run(provider.generate("Explain gravity to a child", "Child", 30, outline=outline))
    first = llm.seen[0]
    assert first["narrationWords"]["max"] >= first["narrationWords"]["min"] > 0 and first["targetSeconds"] > 0
    assert any("problem" in ctx and str(ctx["narrationWords"]["max"]) in ctx["problem"] for ctx in llm.seen)  # told what went wrong
    assert llm.scene_calls == 2 * len(outline.scenes)  # exactly one extra try per scene, not more


def test_a_longer_video_gets_longer_scenes_and_a_single_scene_rewrite_keeps_its_length():
    from app.services.lesson_generator import narration_budget

    short, long_ = narration_budget(30, 2), narration_budget(180, 9)
    assert abs(short["targetSeconds"] - 14) <= 1 and abs(long_["targetSeconds"] - 19) <= 1
    rewrite = narration_budget(12, 1)  # regenerate(): the scene keeps about its current duration
    assert rewrite["targetSeconds"] in (11, 12)
