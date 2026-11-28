import pytest

from app.core.config import settings
from app.services import result_store


@pytest.fixture(autouse=True)
def tmp_results(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "results_dir", tmp_path / "results")


def test_result_lifecycle_files(tmp_path):
    rid = result_store.create_result("Explain Newton's laws", "Child", 45, "Newton")
    folder = settings.results_dir / rid
    assert (folder / "request.json").is_file() and (folder / "meta.json").is_file()

    result_store.save_outline(rid, {"title": "Newton", "scenes": []})
    result_store.save_storyboard(rid, {"title": "Newton", "totalDuration": 20, "scenes": [{"id": "scene-1"}]})
    wav = tmp_path / "a.wav"
    wav.write_bytes(b"RIFF")
    result_store.copy_audio(rid, "scene-1", wav)
    result_store.video_path(rid, "scene-1").write_bytes(b"mp4")
    result_store.save_export(rid, "explainmotion.mp4", b"x")

    loaded = result_store.load_result(rid)
    assert loaded["storyboard"]["title"] == "Newton"
    assert loaded["videos"] == {"scene-1": f"/results/{rid}/videos/scene-1.mp4"}
    assert (folder / "audio" / "scene-1.wav").is_file() and (folder / "exports" / "explainmotion.mp4").is_file()

    listing = result_store.list_results()
    assert listing[0]["id"] == rid and listing[0]["sceneCount"] == 1 and listing[0]["hasVideo"] is True

    result_store.delete_result(rid)
    assert result_store.list_results() == []


def test_rejects_path_traversal():
    for bad in ("../etc", "a/b", ""):
        with pytest.raises(result_store.ResultNotFound):
            result_store.result_dir(bad)


def test_in_progress_clips_are_not_listed_and_counts(tmp_path):
    rid = result_store.create_result("x", "a", 10, "T")
    result_store.video_path(rid, "scene-1").write_bytes(b"1")
    result_store.video_path(rid, "scene-2").write_bytes(b"2")
    (result_store.result_dir(rid) / "videos" / "scene-3.tmp.mp4").write_bytes(b"partial")
    assert sorted(result_store.load_result(rid)["videos"]) == ["scene-1", "scene-2"]
    assert result_store.list_results()[0]["videoCount"] == 2
