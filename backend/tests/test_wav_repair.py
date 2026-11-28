import json
import struct
import wave

from app.core.config import settings
from app.services.data_repair import repair_saved_data
from app.services.wav_fix import repair_wav, repair_wav_file


def streamed_wav(seconds: float, rate: int = 24000) -> bytes:
    """A WAV the way OpenAI streams it: placeholder sizes of 0xFFFFFFFF."""
    pcm = b"\x01\x00" * int(seconds * rate)
    return b"RIFF" + struct.pack("<I", 0xFFFFFFFF) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16) \
        + b"data" + struct.pack("<I", 0xFFFFFFFF) + pcm


def test_placeholder_length_is_replaced_by_the_real_length(tmp_path):
    fixed, seconds = repair_wav(streamed_wav(6.5))
    assert seconds == 6.5
    path = tmp_path / "a.wav"
    path.write_bytes(fixed)
    with wave.open(str(path)) as w:  # the standard reader now agrees with the real length
        assert abs(w.getnframes() / w.getframerate() - 6.5) < 0.001


def test_correct_wav_is_left_alone_and_junk_is_rejected(tmp_path):
    good, _ = repair_wav(streamed_wav(2))
    assert repair_wav(good) == (good, 2.0)
    path = tmp_path / "x.wav"
    path.write_bytes(b"nope")
    assert repair_wav_file(path) is None


def test_saved_lessons_with_broken_timing_are_repaired(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "results_dir", tmp_path / "results")
    monkeypatch.setattr(settings, "narration_asset_dir", tmp_path / "generated_audio")
    (tmp_path / "generated_audio").mkdir()
    (tmp_path / "generated_audio" / "narr_1.wav").write_bytes(streamed_wav(6.65))
    folder = tmp_path / "results" / "r1"
    (folder / "audio").mkdir(parents=True)
    (folder / "audio" / "scene-1.wav").write_bytes(streamed_wav(6.65))
    audio = {
        "sceneId": "scene-1", "narrationText": "Spoons scoop and forks poke. Try it!", "voiceId": "marin", "assetId": "narr_1",
        "audioAssetUrl": "/audio/narr_1.wav", "audioDuration": 89478.485, "wordTimestamps": [], "generationStatus": "ready",
    }
    board = {"scenes": [{"id": "scene-1", "duration": 60, "narrationAudio": audio, "subtitles": []}], "totalDuration": 60}
    (folder / "storyboard.json").write_text(json.dumps(board))
    (folder / "meta.json").write_text(json.dumps({"id": "r1", "totalDuration": 60}))

    counts = repair_saved_data()
    fixed = json.loads((folder / "storyboard.json").read_text())
    scene = fixed["scenes"][0]
    assert counts["storyboards"] == 1 and scene["narrationAudio"]["audioDuration"] == 6.65
    assert scene["duration"] == 8 and fixed["totalDuration"] == 8  # ceil(6.65) + 1
    assert scene["subtitles"] and scene["subtitles"][-1]["endTime"] <= 6.7
    assert json.loads((folder / "meta.json").read_text())["totalDuration"] == 8
    with wave.open(str(tmp_path / "generated_audio" / "narr_1.wav")) as w:
        assert w.getnframes() / w.getframerate() < 7

    assert repair_saved_data() == {"wav": 0, "audio_meta": 0, "storyboards": 0}  # running it again changes nothing
