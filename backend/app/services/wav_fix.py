"""Read and repair WAV files that were streamed with an unknown length.

OpenAI's speech endpoint streams WAV audio whose RIFF and data chunk sizes are the placeholder 0xFFFFFFFF. Reading the
length from that header gives a duration of about 89,000 seconds. The real length is whatever audio actually follows.
"""
import struct
from pathlib import Path

_UNKNOWN = {0, 0xFFFFFFFF}


def repair_wav(data: bytes) -> tuple[bytes, float]:
    """Return (wav with a correct header, duration in seconds). Raises ValueError if this is not PCM WAV data."""
    if len(data) < 44 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise ValueError("Not a WAV file.")
    pos = 12
    channels = rate = bits = 0
    data_start = None
    declared = 0
    while pos + 8 <= len(data):
        kind = data[pos:pos + 4]
        size = struct.unpack("<I", data[pos + 4:pos + 8])[0]
        body = pos + 8
        if kind == b"fmt ":
            _, channels, rate, _, _, bits = struct.unpack("<HHIIHH", data[body:body + 16])
        elif kind == b"data":
            data_start, declared = body, size
            break
        pos = body + size + (size & 1)
    if data_start is None or channels <= 0 or rate <= 0 or bits <= 0:
        raise ValueError("Invalid WAV header.")
    block = channels * (bits // 8)
    available = len(data) - data_start
    length = available if declared in _UNKNOWN or declared > available else declared
    length -= length % block
    fixed = bytearray(data[:data_start + length])
    struct.pack_into("<I", fixed, 4, len(fixed) - 8)
    struct.pack_into("<I", fixed, data_start - 4, length)
    return bytes(fixed), round(length / block / rate, 3)


def repair_wav_file(path: Path) -> float | None:
    """Fix a WAV file in place if its header is wrong. Returns its real duration, or None if it cannot be read."""
    try:
        data = path.read_bytes()
        fixed, seconds = repair_wav(data)
    except (OSError, ValueError, struct.error):
        return None
    if fixed != data:
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_bytes(fixed)
        tmp.replace(path)
    return seconds
