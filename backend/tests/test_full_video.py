import asyncio
import base64
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.providers.demo_provider import DemoProvider
from app.services import full_video, result_store
from app.services.gemini_video_generator import GeminiVideoError
from media_helpers import HAS_FFMPEG, make_clip

SCRIPT = (
    "Hi friends! Have you ever wondered why a ball keeps rolling? Let's find out. "
    "When I push the ball it speeds up. A bigger push makes it go faster. "
    "So remember: things keep moving until something pushes back. Great job!"
)


def fit(text: str, max_words: int) -> str:
    """Whole sentences of `text` that fit in max_words (what a well-behaved model does)."""
    out, count = [], 0
    for sentence in text.split(". "):
        n = len(sentence.split())
        if count + n > max_words:
            break
        out.append(sentence.rstrip(".") + ".")
        count += n
    return " ".join(out)


class FakeLLM:
    client = None

    def __init__(self):
        self.calls = []

    async def generate_structured(self, *, instructions, input_text, output_model):
        ctx = json.loads(input_text)
        self.calls.append((output_model.__name__, ctx))
        if output_model is full_video.Core:
            spoken = fit(SCRIPT, ctx["maxWords"])
            return full_video.Core(
                title="Why Things Move", overview="One. Two.", presenter="Milo, an animated fox in a yellow raincoat.",
                setting="A bright playroom.", continuity="Milo, yellow raincoat, playroom, 3D cartoon.", bible="BIBLE " * 80,
                spokenScript=spoken,
            )
        return full_video.VisualPrompt(prompt="[0-4s] Milo waves. [4-8s] Milo pushes the ball.")


@pytest.fixture
def board(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "results_dir", tmp_path / "results")
    monkeypatch.setattr(settings, "video_asset_dir", tmp_path / "generated_videos")
    b = asyncio.run(DemoProvider().generate("Explain Newton's laws to a child", "Child", 45))
    b.resultId = result_store.create_result("Newton", "Child", 45, b.title)
    return b


class FakeGen:
    """Stands in for the Gemini client: every call is an independent, fresh clip."""

    def __init__(self, fail_on: int | None = None, real: bool = False):
        self.calls, self.fail_on, self.real = [], fail_on, real

    def _generate_clip(self, http, storyboard, scene, dest, prompt=None, seconds=None, reference_images=None, resolution=None, return_id=False):
        self.calls.append({"seconds": seconds, "resolution": resolution, "prompt": prompt, "refs": reference_images})
        if self.fail_on is not None and scene.id == f"part-{self.fail_on}":
            raise GeminiVideoError("blocked by safety filters")
        if self.real:  # a real, identically encoded clip, like Gemini returns
            make_clip(dest, 1, "red" if scene.id.endswith("1") else "green", 300 if scene.id.endswith("1") else 500)
        else:
            dest.write_bytes(b"MP4-" + scene.id.encode())
        return dest


class Images:
    async def generate(self, **kw):
        return SimpleNamespace(data=[SimpleNamespace(b64_json=base64.b64encode(b"PNG").decode())])


class Trans:
    async def create(self, **kw):
        return SimpleNamespace(text="hello there")


CLIENT = SimpleNamespace(images=Images(), audio=SimpleNamespace(transcriptions=Trans()))


def test_any_length_is_split_into_equal_parts_of_at_most_fifteen_seconds():
    assert full_video.plan_segments(30) == [15, 15]
    assert full_video.plan_segments(15) == [15] and full_video.plan_segments(10) == [10]
    assert full_video.plan_segments(25) == [13, 12] and full_video.plan_segments(45) == [15, 15, 15]
    assert full_video.plan_segments(120) == [15] * 8
    for total in range(10, 601):
        plan = full_video.plan_segments(total)
        assert sum(plan) == total and all(3 <= p <= 15 for p in plan)
    assert sum(full_video.plan_segments(9999)) == 600  # a safety cap, not a product limit


def test_script_is_single_with_one_prompt_and_no_segments(board):
    llm = FakeLLM()
    script = asyncio.run(full_video.generate_full_script(board, 30, llm))
    dumped = script.model_dump(mode="json")
    assert "parts" not in dumped and dumped["spokenScript"] == fit(SCRIPT, 58) and dumped["visualPrompt"].startswith("[0-4s]")
    assert script.totalSeconds == 30 and [n for n, _ in llm.calls] == ["Core", "VisualPrompt"]  # two GPT calls in total
    assert llm.calls[0][1]["maxWords"] == 58 and "segmentSeconds" not in llm.calls[0][1]
    assert llm.calls[1][1]["scriptTheCharacterSpeaks"] == dumped["spokenScript"]


def test_split_keeps_every_word_in_order():
    for plan in ([15, 15], [13, 12], [15], [15, 15, 15], [10] * 6):
        chunks = full_video.split_script(SCRIPT, plan)
        assert len(chunks) == len(plan) and all(chunks)
        assert " ".join(chunks).split() == SCRIPT.split()
    one_sentence = "word " * 40
    assert " ".join(full_video.split_script(one_sentence, [15, 15])).split() == one_sentence.split()


def test_call_prompt_uses_the_single_prompt_and_window(board):
    script = asyncio.run(full_video.generate_full_script(board, 30, FakeLLM()))
    seconds = full_video.plan_segments(30)
    words = full_video.split_script(script.spokenScript, seconds)
    first = full_video.call_prompt(script, 0, seconds, words[0], True)
    second = full_video.call_prompt(script, 1, seconds, words[1], True)
    single = full_video.call_prompt(script, 0, [15], script.spokenScript, False)
    assert script.visualPrompt in first and script.visualPrompt in second and "REFERENCE IMAGE" in first
    assert "part 1 of 2" in first and "part 2 of 2" in second and "seconds 15-30" in second
    assert "part 1 of 2" not in single and "REFERENCE" not in single and script.spokenScript in single


def test_old_segmented_scripts_still_load():
    old = {
        "title": "T", "totalSeconds": 30, "overview": "o", "presenter": "p", "setting": "s", "continuity": "c", "bible": "b",
        "fullScript": "A. B. C.", "generatedAt": "",
        "parts": [
            {"partNumber": 1, "spokenScript": "A.", "clipSeconds": 10, "visualPrompt": "v1"},
            {"partNumber": 2, "spokenScript": "B. C.", "clipSeconds": 10, "visualPrompt": "v2"},
        ],
    }
    script = full_video.FullScript.model_validate(old)
    assert script.spokenScript == "A. B. C." and script.visualPrompt == "v1\n\nv2"


def test_thirty_seconds_makes_two_independent_clips_of_fifteen(board):
    script = asyncio.run(full_video.generate_full_script(board, 30, FakeLLM()))
    gen = FakeGen()
    manifest = asyncio.run(full_video.generate_full_video(board.resultId, script, CLIENT, gen, "draft"))

    assert sorted(c["seconds"] for c in gen.calls) == [15, 15] and all(c["resolution"] == "360p" for c in gen.calls)
    assert all(c["refs"] and script.visualPrompt in c["prompt"] for c in gen.calls)  # same reference image + the one prompt
    assert [p["part"] for p in manifest["parts"]] == [1, 2] and manifest["totalSeconds"] == 30
    assert manifest["joined"] is False and "could not be joined" in manifest["warning"]  # fake bytes: safe fallback
    assert [p["clipSeconds"] for p in manifest["parts"]] == [15, 15]
    folder = settings.results_dir / board.resultId / "full_video"
    assert (folder / "part-1.mp4").is_file() and (folder / "part-2.mp4").is_file()
    assert sorted(p.name for p in (settings.video_asset_dir / board.resultId).glob("single-video-part-*.mp4")) == [
        "single-video-part-1.mp4", "single-video-part-2.mp4",
    ]
    assert (settings.results_dir / board.resultId / "full_video_presenter.png").read_bytes() == b"PNG"
    assert result_store.load_result(board.resultId)["fullVideo"]["parts"][1]["url"].endswith("/full_video/part-2.mp4")


def test_one_failed_part_keeps_the_other(board):
    script = asyncio.run(full_video.generate_full_script(board, 30, FakeLLM()))
    manifest = asyncio.run(full_video.generate_full_video(board.resultId, script, CLIENT, FakeGen(fail_on=2), "draft"))
    assert manifest["warning"] and "Part 2" in manifest["warning"]
    assert manifest["totalSeconds"] == 15 and [p["part"] for p in manifest["parts"]] == [1]

    with pytest.raises(GeminiVideoError):  # nothing was made at all
        asyncio.run(full_video.generate_full_video(board.resultId, script, CLIENT, AllFail(), "draft"))


class AllFail(FakeGen):
    def _generate_clip(self, *a, **k):
        raise GeminiVideoError("blocked")


def test_fifteen_seconds_or_less_is_exactly_one_gemini_call(board):
    script = asyncio.run(full_video.generate_full_script(board, 15, FakeLLM()))
    gen = FakeGen()
    manifest = asyncio.run(full_video.generate_full_video(board.resultId, script, CLIENT, gen, "draft"))
    assert len(gen.calls) == 1 and gen.calls[0]["seconds"] == 15 and "part 1 of 2" not in gen.calls[0]["prompt"]
    assert manifest["joined"] is True and manifest["parts"][0]["url"].endswith("/part-1.mp4")
    assert (settings.video_asset_dir / board.resultId / "single-video.mp4").is_file()


def test_script_too_long_for_the_video_is_refused_before_any_call(board):
    script = asyncio.run(full_video.generate_full_script(board, 10, FakeLLM()))
    script.spokenScript = "word " * 60
    gen = FakeGen()
    with pytest.raises(ValueError):
        asyncio.run(full_video.generate_full_video(board.resultId, script, None, gen, "draft"))
    assert gen.calls == []  # nothing was sent to Gemini
    client = TestClient(app)
    assert client.put(f"/api/results/{board.resultId}/full-script", json=script.model_dump(mode="json")).status_code == 422


def test_api_script_edit_and_generate_requires_script_first(board, monkeypatch):
    from app.providers import openai_json_llm

    monkeypatch.setattr(openai_json_llm, "OpenAIJsonLLM", lambda *a, **k: FakeLLM())
    client = TestClient(app)
    payload = {"storyboard": board.model_dump(mode="json"), "totalSeconds": 20}

    assert client.post("/api/full-video/generate", json={"storyboard": payload["storyboard"], "quality": "draft"}).status_code == 409
    assert client.post("/api/full-video/script", json={**payload, "totalSeconds": 601}).status_code == 422  # above the cap
    assert client.post("/api/full-video/script", json={**payload, "totalSeconds": 9}).status_code == 422  # below the minimum

    data = client.post("/api/full-video/script", json=payload).json()
    script = data["script"]
    assert data["resultId"] == board.resultId and "parts" not in script and script["totalSeconds"] == 20
    folder = settings.results_dir / board.resultId / "full_video"
    assert (folder / "script.json").is_file() and (folder / "script.md").is_file()

    script["spokenScript"] = "Short and sweet."
    script["visualPrompt"] = "[0-4s] My own prompt."
    saved = client.put(f"/api/results/{board.resultId}/full-script", json=script).json()
    assert saved["spokenScript"] == "Short and sweet." and saved["visualPrompt"].startswith("[0-4s] My own")
    assert client.get(f"/api/results/{board.resultId}").json()["fullScript"]["spokenScript"] == "Short and sweet."


def test_too_long_script_is_shortened_once(board):
    class Chatty(FakeLLM):
        async def generate_structured(self, *, instructions, input_text, output_model):
            ctx = json.loads(input_text)
            if output_model is full_video.Core and "problem" not in ctx:
                self.calls.append(("Core", ctx))
                return full_video.Core(
                    title="T", overview="o", presenter="p", setting="s", continuity="c", bible="b", spokenScript="word " * 80
                )
            return await super().generate_structured(instructions=instructions, input_text=input_text, output_model=output_model)

    llm = Chatty()
    script = asyncio.run(full_video.generate_full_script(board, 15, llm))
    assert [n for n, _ in llm.calls].count("Core") == 2 and "problem" in llm.calls[1][1]
    full_video.check_fits(script)  # now fits


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg is only used here to make and verify test clips")
def test_two_parts_are_joined_into_one_file_right_after_generation(board):
    from app.services.mp4_merge import validate_mp4

    script = asyncio.run(full_video.generate_full_script(board, 30, FakeLLM()))
    manifest = asyncio.run(full_video.generate_full_video(board.resultId, script, CLIENT, FakeGen(real=True), "draft"))

    assert manifest["joined"] is True and manifest["warning"] is None and len(manifest["parts"]) == 1
    assert manifest["parts"][0]["url"].endswith("/full_video/video.mp4") and manifest["parts"][0]["clipSeconds"] == 30
    folder = settings.results_dir / board.resultId / "full_video"
    assert abs(validate_mp4(folder / "video.mp4")["duration"] - 2.0) < 0.1  # two 1-second test clips
    assert (folder / "part-1.mp4").is_file() and (folder / "part-2.mp4").is_file()  # the parts are kept as well
    assert (settings.video_asset_dir / board.resultId / "single-video.mp4").is_file()
    assert result_store.load_result(board.resultId)["fullVideo"]["joined"] is True


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg is only used here to make and verify test clips")
def test_join_an_already_generated_video_for_free(board):
    folder = settings.results_dir / board.resultId / "full_video"
    folder.mkdir()
    make_clip(folder / "part-1.mp4", 1, "red", 300)
    make_clip(folder / "part-2.mp4", 1, "green", 500)
    manifest = {
        "quality": "draft", "totalSeconds": 30, "joined": False, "generatedAt": "", "warning": "old",
        "parts": [
            {"part": 1, "url": f"/results/{board.resultId}/full_video/part-1.mp4", "clipSeconds": 15, "speechMatch": 1.0, "transcript": "a"},
            {"part": 2, "url": f"/results/{board.resultId}/full_video/part-2.mp4", "clipSeconds": 15, "speechMatch": 1.0, "transcript": "b"},
        ],
        "presenterImage": None,
    }
    (folder / "manifest.json").write_text(json.dumps(manifest))
    client = TestClient(app)

    data = client.post(f"/api/results/{board.resultId}/full-video/merge").json()
    assert data["joined"] is True and len(data["parts"]) == 1 and data["parts"][0]["clipSeconds"] == 30 and data["warning"] is None
    assert (folder / "video.mp4").is_file() and (settings.video_asset_dir / board.resultId / "single-video.mp4").is_file()
    assert client.post(f"/api/results/{board.resultId}/full-video/merge").json()["joined"] is True  # idempotent
    assert client.get(f"/api/results/{board.resultId}").json()["fullVideo"]["joined"] is True


def test_join_existing_reports_problems_instead_of_crashing(board):
    client = TestClient(app)
    assert client.post(f"/api/results/{board.resultId}/full-video/merge").status_code == 409  # nothing generated yet
    assert client.post("/api/results/does-not-exist/full-video/merge").status_code == 404
    folder = settings.results_dir / board.resultId / "full_video"
    folder.mkdir()
    (folder / "part-1.mp4").write_bytes(b"junk")
    (folder / "part-2.mp4").write_bytes(b"junk")
    parts = [{"part": i, "url": f"/results/{board.resultId}/full_video/part-{i}.mp4", "clipSeconds": 15} for i in (1, 2)]
    (folder / "manifest.json").write_text(json.dumps({"quality": "draft", "totalSeconds": 30, "joined": False, "parts": parts}))
    assert client.post(f"/api/results/{board.resultId}/full-video/merge").status_code == 409
    assert (folder / "part-1.mp4").read_bytes() == b"junk"  # the originals are never touched


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg is only used here to make and verify test clips")
def test_forty_five_seconds_is_three_calls_joined_into_one_video(board):
    script = asyncio.run(full_video.generate_full_script(board, 45, FakeLLM()))
    gen = FakeGen(real=True)
    manifest = asyncio.run(full_video.generate_full_video(board.resultId, script, CLIENT, gen, "draft"))
    assert sorted(c["seconds"] for c in gen.calls) == [15, 15, 15]
    assert manifest["joined"] is True and len(manifest["parts"]) == 1 and manifest["callCount"] == 3 and manifest["warning"] is None
    assert manifest["parts"][0]["clipSeconds"] == 45
    assert manifest["parts"][0]["url"].endswith("/full_video/video.mp4")


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg is only used here to make and verify test clips")
def test_a_failed_part_is_retried_alone_and_nothing_is_paid_twice(board):
    script = asyncio.run(full_video.generate_full_script(board, 45, FakeLLM()))

    first = FakeGen(fail_on=2, real=True)
    manifest = asyncio.run(full_video.generate_full_video(board.resultId, script, CLIENT, first, "draft"))
    assert len(first.calls) == 3 and "Part 2 could not be generated" in manifest["warning"] and "not paid for twice" in manifest["warning"]
    assert manifest["joined"] is False and [p["part"] for p in manifest["parts"]] == [1, 2]  # the two finished parts are kept

    retry = FakeGen(real=True)
    manifest = asyncio.run(full_video.generate_full_video(board.resultId, script, CLIENT, retry, "draft"))
    assert len(retry.calls) == 1 and manifest["reusedParts"] == 2  # only the missing part is generated (and paid for)
    assert manifest["joined"] is True and manifest["warning"] is None and manifest["totalSeconds"] == 45

    again = FakeGen(real=True)
    asyncio.run(full_video.generate_full_video(board.resultId, script, CLIENT, again, "draft"))
    assert len(again.calls) == 0  # identical request: everything is reused, nothing is charged

    script.visualPrompt += " A new detail."  # a changed prompt makes the old parts out of date
    changed = FakeGen(real=True)
    asyncio.run(full_video.generate_full_video(board.resultId, script, CLIENT, changed, "draft"))
    assert len(changed.calls) == 3

    final_quality = FakeGen(real=True)
    asyncio.run(full_video.generate_full_video(board.resultId, script, CLIENT, final_quality, "final"))
    assert len(final_quality.calls) == 3  # a different quality is a different video


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg is only used here to make and verify test clips")
def test_a_two_minute_video_is_eight_parts_joined(board):
    script = asyncio.run(full_video.generate_full_script(board, 120, FakeLLM()))
    gen = FakeGen(real=True)
    manifest = asyncio.run(full_video.generate_full_video(board.resultId, script, CLIENT, gen, "draft"))
    assert len(gen.calls) == 8 and manifest["joined"] is True and manifest["parts"][0]["clipSeconds"] == 120
    assert manifest["parts"][0]["speechMatch"] is None  # too long to transcribe in one go: the check is skipped
