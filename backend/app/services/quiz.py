"""A short multiple-choice quiz (5 to 10 questions) written by GPT from what the lesson actually teaches."""
import json
import random
from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.storyboard import Storyboard

MIN_QUESTIONS = 5
MAX_QUESTIONS = 10

_INSTRUCTIONS = """You are a friendly teacher writing a short quiz to check that students understood a lesson. Write exactly `count` multiple-choice questions based ONLY on what the lesson taught (see `lesson`: each scene's spoken explanation, key points and examples). Never ask about anything the lesson did not say.

Simple and fair:
- Use the SAME simple words and reading level as the lesson (`teachingLevel`, `audience`). Short questions, no tricks, no double negatives, no trivia.
- Mix the question types: about 40% remember (what is it / what does it do), about 40% understand (why / how does it work), about 20% apply (what would happen in this new everyday situation).
- Follow the order in which the lesson taught things, covering every main idea at least once.
- Each question has exactly 4 options: ONE clearly correct answer and 3 plausible but wrong answers that come from common mistakes. Options are short (under 12 words), parallel in style, and never "all of the above" or "none of the above". Do not make the correct option the longest one.
- `answerIndex` is the position (0-3) of the correct option in `options`.
- `explanation`: one or two simple sentences saying why the answer is right, in the lesson's own words, so the student learns from it.
- `sceneId` is the id of the scene the question comes from.
Return JSON with: title (a friendly quiz title) and questions (array of objects with id, question, options, answerIndex, explanation, sceneId)."""


class QuizQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    question: str = Field(max_length=300)
    options: list[str] = Field(min_length=3, max_length=4)
    answerIndex: int = Field(ge=0)
    explanation: str = Field(default="", max_length=400)
    sceneId: str | None = None

    @model_validator(mode="after")
    def _answer_is_an_option(self):
        if self.answerIndex >= len(self.options):
            raise ValueError("answerIndex must point at one of the options")
        if len({o.strip().lower() for o in self.options}) != len(self.options):
            raise ValueError("options must be different from each other")
        return self


class Quiz(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str
    questions: list[QuizQuestion] = Field(min_length=1, max_length=MAX_QUESTIONS)
    generatedAt: str = ""


def _shuffled(question: QuizQuestion, rng: random.Random) -> QuizQuestion:
    """Models like to put the right answer first or last; mix the options and keep answerIndex correct."""
    order = list(range(len(question.options)))
    rng.shuffle(order)
    return question.model_copy(update={
        "options": [question.options[i] for i in order],
        "answerIndex": order.index(question.answerIndex),
    })


async def generate_quiz(storyboard: Storyboard, count: int, llm) -> Quiz:
    count = max(MIN_QUESTIONS, min(MAX_QUESTIONS, int(count)))
    lesson = [
        {
            "sceneId": s.id,
            "title": s.title,
            "explanation": s.narration,
            "keyPoints": ([s.lesson.headline, s.lesson.explain, s.lesson.example, s.lesson.takeaway, s.lesson.formula or ""]
                          + [f"{i.label}: {i.detail}" for i in s.lesson.items]) if s.lesson else [],
        }
        for s in storyboard.scenes
    ]
    request = {
        "topic": storyboard.title,
        "audience": storyboard.targetAudience,
        "teachingLevel": storyboard.teachingLevel,
        "count": count,
        "lesson": lesson,
    }
    quiz = await llm.generate_structured(instructions=_INSTRUCTIONS, input_text=json.dumps(request, ensure_ascii=False), output_model=Quiz)
    if len(quiz.questions) < MIN_QUESTIONS:  # ask once more, naming the problem
        request["problem"] = f"You wrote {len(quiz.questions)} questions; write exactly {count}."
        quiz = await llm.generate_structured(instructions=_INSTRUCTIONS, input_text=json.dumps(request, ensure_ascii=False), output_model=Quiz)
    rng = random.Random(storyboard.title + str(count))
    questions = [_shuffled(q, rng) for q in quiz.questions[:count]]
    for number, q in enumerate(questions, start=1):
        q.id = f"q{number}"
    return Quiz(title=quiz.title, questions=questions, generatedAt=datetime.now(timezone.utc).isoformat(timespec="seconds"))
