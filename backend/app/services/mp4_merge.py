"""Join MP4 files end to end in pure Python (no FFmpeg, no re-encoding, no quality loss).

It works on the container level: the sample tables (durations, sizes, chunk offsets, key frames) of every input are
combined and the media data (`mdat`) of the inputs is stored one after the other. This is only valid when all inputs
were encoded the same way (same codec settings, resolution, frame rate and audio format), which is true for clips
made by the same Gemini model with the same settings. Anything else raises `MergeError`, and the caller keeps the
separate files instead. The result is checked by `validate_mp4` before it is accepted.

Supported: non-fragmented MP4 with one `mdat` (what Gemini returns). Not supported: fragmented MP4 (moof), co64 files
larger than 4 GB, mixed encodings.
"""
import os
import struct
from dataclasses import dataclass, field
from pathlib import Path

CONTAINERS = {b"moov", b"trak", b"mdia", b"minf", b"stbl", b"edts", b"dinf"}


class MergeError(RuntimeError):
    """The files cannot be joined safely."""


# ---------------------------------------------------------------------------------------------------------------------
# box tree
# ---------------------------------------------------------------------------------------------------------------------

@dataclass
class Box:
    type: bytes
    payload: bytes = b""
    children: list["Box"] | None = None
    start: int = 0  # where the payload starts in the source file

    def find(self, kind: bytes) -> "Box | None":
        return next((c for c in self.children or [] if c.type == kind), None)

    def find_all(self, kind: bytes) -> list["Box"]:
        return [c for c in self.children or [] if c.type == kind]


def _parse(data: bytes, start: int, end: int, depth: int = 0) -> list[Box]:
    boxes: list[Box] = []
    pos = start
    while pos + 8 <= end:
        size, kind = struct.unpack(">I4s", data[pos:pos + 8])
        header = 8
        if size == 1:
            if pos + 16 > end:
                raise MergeError("Broken MP4 box header.")
            size = struct.unpack(">Q", data[pos + 8:pos + 16])[0]
            header = 16
        elif size == 0:
            size = end - pos
        if size < header or pos + size > end:
            raise MergeError("Broken MP4 box size.")
        body_start, body_end = pos + header, pos + size
        if kind in CONTAINERS and depth < 8:
            boxes.append(Box(kind, children=_parse(data, body_start, body_end, depth + 1), start=body_start))
        else:
            boxes.append(Box(kind, payload=data[body_start:body_end], start=body_start))
        pos += size
    return boxes


def _serialize(box: Box) -> bytes:
    body = b"".join(_serialize(c) for c in box.children) if box.children is not None else box.payload
    size = 8 + len(body)
    if size > 0xFFFFFFFF:
        raise MergeError("MP4 box too large.")
    return struct.pack(">I4s", size, box.type) + body


# ---------------------------------------------------------------------------------------------------------------------
# sample tables
# ---------------------------------------------------------------------------------------------------------------------

@dataclass
class Track:
    handler: bytes
    timescale: int
    media_duration: int
    movie_duration: int
    stsd: bytes
    hdlr: bytes
    stts: list[tuple[int, int]]
    ctts: list[tuple[int, int]] | None
    ctts_version: int
    stss: list[int] | None
    stsc: list[tuple[int, int, int]]
    sizes: list[int]
    chunk_offsets: list[int]
    elst_duration: int | None  # presented duration from the edit list (movie timescale)
    trak: Box = field(repr=False, default=None)  # type: ignore[assignment]

    @property
    def samples(self) -> int:
        return len(self.sizes)


def _u32(data: bytes, pos: int) -> int:
    return struct.unpack(">I", data[pos:pos + 4])[0]


def _read_table(payload: bytes, fmt: str, size: int, header: int = 8) -> list[tuple]:
    count = _u32(payload, 4)
    if len(payload) < header + count * size:
        raise MergeError("Truncated sample table.")
    return [struct.unpack_from(fmt, payload, header + i * size) for i in range(count)]


def _full_box_duration(payload: bytes, v0_offset: int, v1_offset: int) -> int:
    version = payload[0]
    if version == 1:
        return struct.unpack_from(">Q", payload, v1_offset)[0]
    return _u32(payload, v0_offset)


def _read_track(trak: Box) -> Track:
    tkhd, mdia = trak.find(b"tkhd"), trak.find(b"mdia")
    if not tkhd or not mdia:
        raise MergeError("Track without header.")
    mdhd, hdlr, minf = mdia.find(b"mdhd"), mdia.find(b"hdlr"), mdia.find(b"minf")
    stbl = minf.find(b"stbl") if minf else None
    if not (mdhd and hdlr and stbl):
        raise MergeError("Track without sample tables.")
    timescale = _u32(mdhd.payload, 12 if mdhd.payload[0] == 0 else 20)
    media_duration = _full_box_duration(mdhd.payload, 16, 24)
    movie_duration = _full_box_duration(tkhd.payload, 20, 28)

    def need(kind: bytes) -> Box:
        box = stbl.find(kind)
        if box is None:
            raise MergeError(f"Missing {kind.decode()} table.")
        return box

    stsz = need(b"stsz").payload
    fixed, count = _u32(stsz, 4), _u32(stsz, 8)
    if fixed:
        sizes = [fixed] * count
    else:
        if len(stsz) < 12 + count * 4:
            raise MergeError("Truncated sample sizes.")
        sizes = list(struct.unpack_from(f">{count}I", stsz, 12))
    if stbl.find(b"co64") is not None and stbl.find(b"stco") is None:
        co = stbl.find(b"co64").payload
        n = _u32(co, 4)
        offsets = list(struct.unpack_from(f">{n}Q", co, 8))
    else:
        co = need(b"stco").payload
        n = _u32(co, 4)
        offsets = list(struct.unpack_from(f">{n}I", co, 8))
    ctts = stbl.find(b"ctts")
    stss = stbl.find(b"stss")
    elst_duration = None
    edts = trak.find(b"edts")
    if edts and edts.find(b"elst"):
        elst = edts.find(b"elst").payload
        version = elst[0]
        entry = 20 if version == 1 else 12
        total = 0
        for i in range(_u32(elst, 4)):
            total += struct.unpack_from(">Q" if version == 1 else ">I", elst, 8 + i * entry)[0]
        elst_duration = total
    return Track(
        handler=hdlr.payload[8:12],
        timescale=timescale,
        media_duration=media_duration,
        movie_duration=movie_duration,
        stsd=need(b"stsd").payload,
        hdlr=hdlr.payload,
        stts=[(int(c), int(d)) for c, d in _read_table(need(b"stts").payload, ">II", 8)],
        ctts=[(int(c), int(o)) for c, o in (_read_table(ctts.payload, ">Ii" if ctts.payload[0] else ">II", 8) if ctts else [])] if ctts else None,
        ctts_version=ctts.payload[0] if ctts else 0,
        stss=[int(v[0]) for v in _read_table(stss.payload, ">I", 4, 8)] if stss else None,
        stsc=[(int(a), int(b), int(c)) for a, b, c in _read_table(need(b"stsc").payload, ">III", 12)],
        sizes=sizes,
        chunk_offsets=offsets,
        elst_duration=elst_duration,
        trak=trak,
    )


@dataclass
class Source:
    path: Path
    ftyp: bytes
    uuid_boxes: list[bytes]
    moov: Box
    tracks: list[Track]
    payload_start: int
    payload: bytes
    movie_timescale: int


def _read_source(path: Path) -> Source:
    data = path.read_bytes()
    top = _parse(data, 0, len(data))
    kinds = [b.type for b in top]
    if b"moof" in kinds:
        raise MergeError(f"{path.name} is a fragmented MP4, which cannot be joined.")
    mdats = [b for b in top if b.type == b"mdat"]
    moov = next((b for b in top if b.type == b"moov"), None)
    ftyp = next((b for b in top if b.type == b"ftyp"), None)
    if len(mdats) != 1 or moov is None or ftyp is None:
        raise MergeError(f"{path.name} is not a plain MP4 (needs ftyp, moov and a single mdat).")
    mvhd = moov.find(b"mvhd")
    if mvhd is None:
        raise MergeError(f"{path.name} has no movie header.")
    tracks = [_read_track(t) for t in moov.find_all(b"trak")]
    if not tracks:
        raise MergeError(f"{path.name} has no tracks.")
    mdat = mdats[0]
    return Source(
        path=path,
        ftyp=_serialize(ftyp),
        uuid_boxes=[_serialize(b) for b in top if b.type == b"uuid"][:1],
        moov=moov,
        tracks=tracks,
        payload_start=mdat.start,
        payload=mdat.payload,
        movie_timescale=_u32(mvhd.payload, 12 if mvhd.payload[0] == 0 else 20),
    )


# ---------------------------------------------------------------------------------------------------------------------
# merge
# ---------------------------------------------------------------------------------------------------------------------

def _runs(pairs: list[tuple[int, int]]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for count, value in pairs:
        if out and out[-1][1] == value:
            out[-1] = (out[-1][0] + count, value)
        else:
            out.append((count, value))
    return out


def _descriptor_length(data: bytes, pos: int) -> tuple[int, int]:
    length = 0
    for _ in range(4):
        byte = data[pos]
        pos += 1
        length = (length << 7) | (byte & 0x7F)
        if not byte & 0x80:
            break
    return length, pos


def _audio_specific_config(esds: bytes) -> bytes | None:
    """The decoder configuration inside an esds box, without the bitrate statistics that vary per clip."""
    try:
        pos = 4  # version + flags
        if esds[pos] != 0x03:
            return None
        _, pos = _descriptor_length(esds, pos + 1)
        flags = esds[pos + 2]
        pos += 3
        if flags & 0x80:
            pos += 2
        if flags & 0x40:
            pos += 1 + esds[pos]
        if flags & 0x20:
            pos += 2
        if esds[pos] != 0x04:
            return None
        _, pos = _descriptor_length(esds, pos + 1)
        pos += 13  # object type, stream type, buffer size, max and average bitrate
        if esds[pos] != 0x05:
            return None
        length, pos = _descriptor_length(esds, pos + 1)
        return esds[pos:pos + length]
    except IndexError:
        return None


def _codec_signature(stsd: bytes) -> list:
    """What must be equal for two clips to decode as one stream (codec, size, sample rate, channels, codec config)."""
    signature = []
    count = _u32(stsd, 4)
    pos = 8
    for _ in range(count):
        size = _u32(stsd, pos)
        entry = stsd[pos:pos + size]
        fmt = entry[4:8]
        info: list = [fmt]
        # a visual entry (avc1, hvc1, av01, ...) is 78 bytes before its child boxes, an audio entry (mp4a, ...) is 36
        is_audio = fmt in (b"mp4a", b"ac-3", b"ec-3", b"Opus", b"fLaC", b"alac")
        child_start = 36 if is_audio else 86
        if is_audio:
            info += [entry[24:26], entry[26:28], entry[32:36]]  # channels, sample size, sample rate
        else:
            info += [entry[32:36]]  # width, height
        for box in _parse(entry, child_start, len(entry)):
            if box.type == b"esds":
                info.append((b"esds", _audio_specific_config(box.payload) or box.payload))
            elif box.type in (b"avcC", b"hvcC", b"av1C", b"vpcC", b"dac3", b"dec3", b"dOps"):
                info.append((box.type, box.payload))
        signature.append(info)
        pos += size
    return signature


def _check_compatible(sources: list[Source]) -> None:
    first = sources[0]
    for other in sources[1:]:
        if len(other.tracks) != len(first.tracks):
            raise MergeError("The clips have a different number of tracks.")
        if other.movie_timescale != first.movie_timescale:
            raise MergeError("The clips use different timescales.")
        for a, b in zip(first.tracks, other.tracks):
            if a.handler != b.handler or a.timescale != b.timescale:
                raise MergeError("The clips have different track types or timescales.")
            if _codec_signature(a.stsd) != _codec_signature(b.stsd):
                raise MergeError("The clips were encoded differently (codec settings, size or format differ).")
            if [s for _, _, s in a.stsc] and any(s != 1 for _, _, s in a.stsc + b.stsc):
                raise MergeError("Unsupported multiple sample descriptions.")


def _full_box(version_flags: bytes, body: bytes) -> bytes:
    return version_flags + body


def _stbl_children(sources: list[Source], index: int, offset_deltas: list[int]) -> list[Box]:
    tracks = [s.tracks[index] for s in sources]
    stts = _runs([pair for t in tracks for pair in t.stts])
    out = [Box(b"stsd", payload=tracks[0].stsd)]
    out.append(Box(b"stts", payload=struct.pack(">II", 0, len(stts)) + b"".join(struct.pack(">II", c, d) for c, d in stts)))

    if any(t.ctts is not None for t in tracks):
        pairs: list[tuple[int, int]] = []
        for t in tracks:
            pairs += t.ctts if t.ctts is not None else [(t.samples, 0)]
        pairs = _runs(pairs)
        version = 1 if any(t.ctts_version == 1 for t in tracks) else 0
        fmt = ">Ii" if version else ">II"
        out.append(Box(b"ctts", payload=struct.pack(">I", version << 24) + struct.pack(">I", len(pairs))
                       + b"".join(struct.pack(fmt, c, o) for c, o in pairs)))

    if any(t.stss is not None for t in tracks):
        keys: list[int] = []
        base = 0
        for t in tracks:
            keys += [k + base for k in (t.stss if t.stss is not None else range(1, t.samples + 1))]
            base += t.samples
        out.append(Box(b"stss", payload=struct.pack(">II", 0, len(keys)) + struct.pack(f">{len(keys)}I", *keys)))

    stsc: list[tuple[int, int, int]] = []
    chunk_base = 0
    for t in tracks:
        stsc += [(first + chunk_base, per, sdi) for first, per, sdi in t.stsc]
        chunk_base += len(t.chunk_offsets)
    out.append(Box(b"stsc", payload=struct.pack(">II", 0, len(stsc)) + b"".join(struct.pack(">III", *e) for e in stsc)))

    sizes = [s for t in tracks for s in t.sizes]
    out.append(Box(b"stsz", payload=struct.pack(">III", 0, 0, len(sizes)) + struct.pack(f">{len(sizes)}I", *sizes)))

    offsets = [o + offset_deltas[i] for i, t in enumerate(tracks) for o in t.chunk_offsets]
    if offsets and (min(offsets) < 0 or max(offsets) > 0xFFFFFFFF):
        raise MergeError("Chunk offsets do not fit (file too large).")
    out.append(Box(b"stco", payload=struct.pack(">II", 0, len(offsets)) + struct.pack(f">{len(offsets)}I", *offsets)))
    return out


def _set_duration(payload: bytes, v0_offset: int, v1_offset: int, value: int) -> bytes:
    data = bytearray(payload)
    if data[0] == 1:
        struct.pack_into(">Q", data, v1_offset, value)
    else:
        if value > 0xFFFFFFFF:
            raise MergeError("Duration too large.")
        struct.pack_into(">I", data, v0_offset, value)
    return bytes(data)


def _new_trak(sources: list[Source], index: int, offset_deltas: list[int]) -> Box:
    tracks = [s.tracks[index] for s in sources]
    first = tracks[0]
    movie_total = sum(t.movie_duration for t in tracks)
    media_total = sum(c * d for t in tracks for c, d in t.stts)  # the frame timing is the authority

    trak = Box(b"trak", children=[])
    for child in first.trak.children or []:
        if child.type == b"tkhd":
            trak.children.append(Box(b"tkhd", payload=_set_duration(child.payload, 20, 28, movie_total)))
        elif child.type == b"edts":
            if all(t.elst_duration is not None for t in tracks) and child.find(b"elst"):
                elst = bytearray(child.find(b"elst").payload)
                version = elst[0]
                entries = _u32(bytes(elst), 4)
                if entries == 1:  # one edit (the usual case): its presented length is the sum of all clips
                    total = sum(t.elst_duration for t in tracks)  # type: ignore[misc]
                    if version == 1:
                        struct.pack_into(">Q", elst, 8, total)
                    else:
                        struct.pack_into(">I", elst, 8, total)
                    trak.children.append(Box(b"edts", children=[Box(b"elst", payload=bytes(elst))]))
            # several edits: dropped (plays from the first frame)
        elif child.type == b"mdia":
            mdia = Box(b"mdia", children=[])
            for m in child.children or []:
                if m.type == b"mdhd":
                    mdia.children.append(Box(b"mdhd", payload=_set_duration(m.payload, 16, 24, media_total)))
                elif m.type == b"minf":
                    minf = Box(b"minf", children=[])
                    for x in m.children or []:
                        if x.type == b"stbl":
                            minf.children.append(Box(b"stbl", children=_stbl_children(sources, index, offset_deltas)))
                        else:
                            minf.children.append(x)
                    mdia.children.append(minf)
                else:
                    mdia.children.append(m)
            trak.children.append(mdia)
        else:
            trak.children.append(child)
    return trak


def _build_moov(sources: list[Source], offset_deltas: list[int]) -> bytes:
    first = sources[0]
    track_count = len(first.tracks)
    traks = [_new_trak(sources, i, offset_deltas) for i in range(track_count)]
    movie_duration = max(_full_box_duration(t.find(b"tkhd").payload, 20, 28) for t in traks)
    moov = Box(b"moov", children=[])
    for child in first.moov.children or []:
        if child.type == b"mvhd":
            moov.children.append(Box(b"mvhd", payload=_set_duration(child.payload, 16, 24, movie_duration)))
        elif child.type == b"trak":
            if traks:
                moov.children.append(traks.pop(0))
        else:
            moov.children.append(child)
    return _serialize(moov)


def merge_mp4(inputs: list[Path], output: Path) -> None:
    """Join `inputs` (in order) into `output`. Raises MergeError, leaving no partial file, if it cannot be done safely."""
    if not inputs:
        raise MergeError("Nothing to join.")
    try:
        sources = [_read_source(Path(p)) for p in inputs]
        _check_compatible(sources)
        ftyp, uuids = sources[0].ftyp, b"".join(sources[0].uuid_boxes)

        # The size of `moov` does not depend on the offset values, so build it once with zero shifts to learn it.
        moov_size = len(_build_moov(sources, [0] * len(sources)))
        payload_total = sum(len(s.payload) for s in sources)
        mdat_header = 8 if payload_total + 8 <= 0xFFFFFFFF else 16
        new_payload_start = len(ftyp) + len(uuids) + moov_size + mdat_header
        deltas, cursor = [], new_payload_start
        for source in sources:
            deltas.append(cursor - source.payload_start)
            cursor += len(source.payload)
        moov = _build_moov(sources, deltas)
        if len(moov) != moov_size:
            raise MergeError("Internal size mismatch while joining.")
        if mdat_header == 16:
            raise MergeError("Result larger than 4 GB is not supported.")

        tmp = output.with_name(output.name + ".joining")
        with tmp.open("wb") as handle:
            handle.write(ftyp)
            handle.write(uuids)
            handle.write(moov)
            handle.write(struct.pack(">I4s", payload_total + 8, b"mdat"))
            for source in sources:
                handle.write(source.payload)
        try:
            validate_mp4(tmp, expected_samples=[sum(s.tracks[i].samples for s in sources) for i in range(len(sources[0].tracks))])
            os.replace(tmp, output)
        finally:
            tmp.unlink(missing_ok=True)
    except MergeError:
        raise
    except (struct.error, IndexError, ValueError, OSError, KeyError, OverflowError) as exc:
        raise MergeError(f"Could not join the clips: {type(exc).__name__}") from exc


# ---------------------------------------------------------------------------------------------------------------------
# validation and info
# ---------------------------------------------------------------------------------------------------------------------

def validate_mp4(path: Path, expected_samples: list[int] | None = None) -> dict:
    """Structural self-check of an MP4: tables agree with each other and every sample lies inside the file."""
    try:
        source = _read_source(path)
        file_size = path.stat().st_size
        total_payload = 0
        durations = []
        for number, track in enumerate(source.tracks):
            if sum(c for c, _ in track.stts) != track.samples:
                raise MergeError("Sample counts disagree.")
            if abs(sum(c * d for c, d in track.stts) - track.media_duration) > track.timescale:  # more than 1 s apart
                raise MergeError("Media duration does not match the sample timing.")
            if track.ctts is not None and sum(c for c, _ in track.ctts) != track.samples:
                raise MergeError("Composition offsets disagree.")
            if track.stss is not None and (not track.stss or max(track.stss) > track.samples or track.stss[0] != 1):
                raise MergeError("Key-frame table is invalid.")
            # walk the chunks and check that every sample is inside the media data
            runs = track.stsc + [(len(track.chunk_offsets) + 1, 0, 1)]
            sample = 0
            for (first, per, _), (nxt, _, _) in zip(runs, runs[1:]):
                for chunk in range(first, nxt):
                    pos = track.chunk_offsets[chunk - 1]
                    for _ in range(per):
                        if sample >= track.samples:
                            raise MergeError("More chunk samples than sample sizes.")
                        end = pos + track.sizes[sample]
                        if pos < source.payload_start or end > source.payload_start + len(source.payload) or end > file_size:
                            raise MergeError("A sample lies outside the media data.")
                        pos = end
                        sample += 1
            if sample != track.samples:
                raise MergeError("Chunk table does not cover all samples.")
            total_payload += sum(track.sizes)
            durations.append(sum(c * d for c, d in track.stts) / track.timescale)
            if expected_samples is not None and track.samples != expected_samples[number]:
                raise MergeError("Unexpected sample count after joining.")
        if total_payload != len(source.payload):
            raise MergeError("Media data size does not match the samples.")
        return {
            "duration": max(durations),
            "tracks": [{"type": t.handler.decode("latin1"), "samples": t.samples} for t in source.tracks],
        }
    except MergeError:
        raise
    except (struct.error, IndexError, ValueError, KeyError) as exc:
        raise MergeError(f"Invalid MP4: {type(exc).__name__}") from exc


def mp4_duration_seconds(path: Path) -> float | None:
    try:
        return validate_mp4(path)["duration"]
    except (MergeError, OSError):
        return None
