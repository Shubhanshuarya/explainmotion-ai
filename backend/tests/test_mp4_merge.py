from pathlib import Path

import pytest

from app.services.mp4_merge import MergeError, merge_mp4, mp4_duration_seconds, validate_mp4
from media_helpers import HAS_FFMPEG, decode_errors, frame_hashes, make_clip

needs_ffmpeg = pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg is only used here to make and verify test clips")
REAL = Path(__file__).resolve().parents[1] / "generated_videos" / "20261128-174339-understanding-traffic-signals"


@needs_ffmpeg
def test_two_clips_become_one_identical_video(tmp_path):
    a, b = make_clip(tmp_path / "a.mp4", 2, "red", 300), make_clip(tmp_path / "b.mp4", 3, "green", 600)
    out = tmp_path / "joined.mp4"
    merge_mp4([a, b], out)

    info = validate_mp4(out)
    assert [t["type"] for t in info["tracks"]] == ["vide", "soun"]
    assert abs(info["duration"] - (mp4_duration_seconds(a) + mp4_duration_seconds(b))) < 0.01
    assert decode_errors(out) == ""  # a real decoder reads the whole file without a single error
    assert frame_hashes(out) == frame_hashes(a) + frame_hashes(b)  # every picture identical, in order
    assert not list(tmp_path.glob("*.joining"))


@needs_ffmpeg
def test_three_clips_and_a_single_clip(tmp_path):
    clips = [make_clip(tmp_path / f"{i}.mp4", 1.5, c, 300 + 100 * i) for i, c in enumerate(["red", "green", "blue"])]
    out = tmp_path / "three.mp4"
    merge_mp4(clips, out)
    assert decode_errors(out) == "" and frame_hashes(out) == sum((frame_hashes(c) for c in clips), [])
    single = tmp_path / "one.mp4"
    merge_mp4([clips[0]], single)
    assert frame_hashes(single) == frame_hashes(clips[0])


@needs_ffmpeg
def test_different_encoding_is_refused_without_leaving_a_file(tmp_path):
    a = make_clip(tmp_path / "a.mp4", 1, size="320x180")
    b = make_clip(tmp_path / "b.mp4", 1, size="640x360")
    out = tmp_path / "bad.mp4"
    with pytest.raises(MergeError):
        merge_mp4([a, b], out)
    assert not out.exists() and not list(tmp_path.glob("*.joining"))


def test_garbage_and_missing_files_are_refused(tmp_path):
    junk = tmp_path / "junk.mp4"
    junk.write_bytes(b"not an mp4 at all" * 10)
    with pytest.raises(MergeError):
        merge_mp4([junk, junk], tmp_path / "x.mp4")
    with pytest.raises(MergeError):
        merge_mp4([], tmp_path / "x.mp4")
    with pytest.raises(MergeError):
        merge_mp4([tmp_path / "missing.mp4"], tmp_path / "x.mp4")
    assert mp4_duration_seconds(junk) is None


@needs_ffmpeg
@pytest.mark.skipif(not (REAL / "single-video-part-1.mp4").exists(), reason="real Gemini clips not present")
def test_real_gemini_clips_join_cleanly(tmp_path):
    a, b = REAL / "single-video-part-1.mp4", REAL / "single-video-part-2.mp4"
    out = tmp_path / "real.mp4"
    merge_mp4([a, b], out)
    info = validate_mp4(out)
    assert abs(info["duration"] - 30.08) < 0.05 and [t["samples"] for t in info["tracks"]] == [720, 1410]
    assert decode_errors(out) == ""
    assert frame_hashes(out) == frame_hashes(a) + frame_hashes(b)
