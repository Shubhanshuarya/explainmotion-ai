import asyncio
import base64
from types import SimpleNamespace

from app.services import presenter_image, result_store


class FakeImages:
    def __init__(self):
        self.calls = 0

    async def generate(self, **kwargs):
        self.calls += 1
        return SimpleNamespace(data=[SimpleNamespace(b64_json=base64.b64encode(b"png%d" % self.calls).decode())])


def board(rid, presenter):
    return SimpleNamespace(resultId=rid, presenter=presenter, setting="studio", animated=True, image_name="p.png")


def run(coro):
    return asyncio.run(coro)


def test_image_is_reused_until_the_character_text_changes(tmp_path, monkeypatch):
    monkeypatch.setattr(result_store, "result_dir", lambda rid: tmp_path)
    client = SimpleNamespace(images=FakeImages())

    first = run(presenter_image.ensure_presenter_image(board("r", "Alex, brown hair"), client))
    again = run(presenter_image.ensure_presenter_image(board("r", "Alex, brown hair"), client))
    assert client.images.calls == 1 and first == again

    changed = run(presenter_image.ensure_presenter_image(board("r", "Robo, a friendly orange robot"), client))
    assert client.images.calls == 2 and changed.read_bytes() == b"png2"


def test_force_redraws_and_old_images_without_a_fingerprint_are_redrawn(tmp_path, monkeypatch):
    monkeypatch.setattr(result_store, "result_dir", lambda rid: tmp_path)
    client = SimpleNamespace(images=FakeImages())
    (tmp_path / "p.png").write_bytes(b"old")  # drawn before fingerprints existed

    run(presenter_image.ensure_presenter_image(board("r", "Alex"), client))
    assert client.images.calls == 1

    run(presenter_image.ensure_presenter_image(board("r", "Alex"), client, force=True))
    assert client.images.calls == 2
