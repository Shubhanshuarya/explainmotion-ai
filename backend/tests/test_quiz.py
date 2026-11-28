import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.providers.demo_provider import DemoProvider
from app.services import quiz as quiz_service
from app.services import result_store


def make_questions(n: int):
    return [
        quiz_service.QuizQuestion(
            id=f"x{i}", question=f"Question {i}?", options=["right", "wrong a", "wrong b", "wrong c"], answerIndex=0,
            explanation="Because.", sceneId="scene-1",
        )
        for i in range(n)
    ]


class FakeLLM:
    def __init__(self, counts=(8,)):
        self.counts, self.calls = list(counts), []

    async def generate_structured(self, *, instructions, input_text, output_model):
        self.calls.append(json.loads(input_text))
        return quiz_service.Quiz(title="Quick check", questions=make_questions(self.counts.pop(0)))


@pytest.fixture
def board(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "results_dir", tmp_path / "results")
    b = asyncio.run(DemoProvider().generate("Explain gravity to a child", "Child", 45))
    b.resultId = result_store.create_result("Gravity", "Child", 45, b.title)
    return b


def test_quiz_has_the_requested_number_of_simple_questions(board):
    for wanted in (5, 8, 10):
        quiz = asyncio.run(quiz_service.generate_quiz(board, wanted, FakeLLM(counts=(10,))))
        assert len(quiz.questions) == wanted and [q.id for q in quiz.questions] == [f"q{i}" for i in range(1, wanted + 1)]
        assert all(len(q.options) == 4 and q.options[q.answerIndex] == "right" for q in quiz.questions)  # answer survives the shuffle
    assert asyncio.run(quiz_service.generate_quiz(board, 99, FakeLLM(counts=(10,)))).questions.__len__() == 10  # capped at 10


def test_correct_answers_are_not_always_in_the_same_place(board):
    quiz = asyncio.run(quiz_service.generate_quiz(board, 10, FakeLLM(counts=(10,))))
    assert len({q.answerIndex for q in quiz.questions}) > 1


def test_too_few_questions_triggers_one_retry_that_names_the_problem(board):
    llm = FakeLLM(counts=(3, 8))
    quiz = asyncio.run(quiz_service.generate_quiz(board, 8, llm))
    assert len(quiz.questions) == 8 and len(llm.calls) == 2 and "exactly 8" in llm.calls[1]["problem"]


def test_the_quiz_is_built_from_the_lesson_content(board):
    llm = FakeLLM()
    asyncio.run(quiz_service.generate_quiz(board, 8, llm))
    sent = llm.calls[0]
    assert sent["count"] == 8 and sent["audience"] == "Child" and len(sent["lesson"]) == len(board.scenes)
    assert sent["lesson"][0]["explanation"] == board.scenes[0].narration


def test_invalid_questions_are_rejected():
    with pytest.raises(ValueError):
        quiz_service.QuizQuestion(id="a", question="?", options=["a", "b", "c"], answerIndex=3)
    with pytest.raises(ValueError):
        quiz_service.QuizQuestion(id="a", question="?", options=["same", "Same", "c"], answerIndex=0)


def test_api_saves_the_quiz_with_the_result(board, monkeypatch):
    from app.providers import openai_json_llm

    monkeypatch.setattr(openai_json_llm, "OpenAIJsonLLM", lambda *a, **k: FakeLLM())
    client = TestClient(app)
    payload = {"storyboard": board.model_dump(mode="json"), "count": 6}
    data = client.post("/api/quiz/generate", json=payload).json()
    assert data["resultId"] == board.resultId and len(data["quiz"]["questions"]) == 6
    assert (settings.results_dir / board.resultId / "quiz.json").is_file()
    assert client.get(f"/api/results/{board.resultId}").json()["quiz"]["title"] == "Quick check"
    assert client.post("/api/quiz/generate", json={**payload, "count": 4}).status_code == 422  # 5 to 10 only
    assert client.post("/api/quiz/generate", json={**payload, "count": 11}).status_code == 422
