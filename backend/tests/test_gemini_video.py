import httpx
import pytest

from app.core.config import settings
from app.providers.demo_provider import DemoProvider
from app.services.gemini_video_generator import GeminiVideoError, GeminiVideoGenerator


def test_extract_video_b64():
    op = {"steps": [{"type": "model_output", "content": [{"type": "video", "data": "QUJD"}]}]}
    assert GeminiVideoGenerator._extract_video_b64(op) == "QUJD"
    assert GeminiVideoGenerator._extract_video_b64({"steps": []}) is None


def test_requires_api_key(monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "")
    with pytest.raises(GeminiVideoError):
        GeminiVideoGenerator("ffmpeg")._generate_clip(httpx.Client(), None, None, None)


def test_generate_clip_polls_and_saves(monkeypatch, tmp_path):
    import asyncio, base64
    monkeypatch.setattr(settings, "gemini_api_key", "k")
    monkeypatch.setattr("time.sleep", lambda _s: None)
    polls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            assert request.url.path.endswith("/interactions")
            return httpx.Response(200, json={"id": "i1", "status": "in_progress", "steps": []})
        polls["n"] += 1
        step = {"type": "model_output", "content": [{"type": "video", "data": base64.b64encode(b"VIDEO").decode()}]}
        return httpx.Response(200, json={"id": "i1", "status": "completed", "steps": [step]})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    sb = asyncio.run(DemoProvider().generate("Cloud basics", "general", 30))
    dest = tmp_path / "c.mp4"
    GeminiVideoGenerator("ffmpeg")._generate_clip(client, sb, sb.scenes[0], dest, prompt="p")
    assert dest.read_bytes() == b"VIDEO" and polls["n"] == 1


def test_request_has_reference_image_resolution_and_uri_fallback(monkeypatch, tmp_path):
    import asyncio, json

    monkeypatch.setattr(settings, "gemini_api_key", "k")
    sent = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            sent["body"] = json.loads(request.content)
            step = {"type": "model_output", "content": [{"type": "video", "uri": "https://files.test/v.mp4"}]}
            return httpx.Response(200, json={"id": "i1", "status": "completed", "steps": [step]})
        return httpx.Response(200, content=b"BIGVIDEO")

    ref = tmp_path / "p.png"
    ref.write_bytes(b"PNG")
    sb = asyncio.run(DemoProvider().generate("Cloud basics", "general", 30))
    dest = tmp_path / "c.mp4"
    GeminiVideoGenerator()._generate_clip(
        httpx.Client(transport=httpx.MockTransport(handler)), sb, sb.scenes[0], dest,
        prompt="p", seconds=8, reference_images=[ref], resolution="360p",
    )
    body = sent["body"]
    assert body["input"][0]["type"] == "image" and body["input"][0]["mime_type"] == "image/png"
    assert body["input"][-1] == {"type": "text", "text": "p"}
    assert body["response_format"]["resolution"] == "360p" and body["response_format"]["duration"] == "8s"
    assert dest.read_bytes() == b"BIGVIDEO"
