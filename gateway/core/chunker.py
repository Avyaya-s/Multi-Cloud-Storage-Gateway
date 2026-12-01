"""Split a byte stream into fixed-size segments without loading it all into memory."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import BinaryIO

MIB = 1024 * 1024
SEGMENT_SIZE = 4 * MIB  # default, and for files of unknown size
LARGE_FILE = 64 * MIB
LARGE_SEGMENT = 16 * MIB


def choose_segment_size(file_size: int | None) -> int:
    """Size-adaptive segments: large files get 16 MiB segments, everything else 4 MiB.

    Every segment costs k+m requests per cloud round, and real clouds bill per request and
    add ~150-300 ms each, so large files gain from fewer, bigger segments (4x fewer requests
    above 64 MiB). Small files do NOT gain from smaller segments: a file under 4 MiB is already
    a single segment, and cutting it up would only multiply requests. Bigger segments cost
    memory (one segment is held while it is encrypted and coded) and make each shard upload
    longer on a slow uplink, so the size is capped at 16 MiB.
    """
    if file_size is not None and file_size > LARGE_FILE:
        return LARGE_SEGMENT
    return SEGMENT_SIZE


@dataclass(frozen=True)
class Segment:
    index: int
    data: bytes
    is_last: bool


def _read_exact(stream: BinaryIO, size: int) -> bytes:
    """Read up to `size` bytes, retrying short reads; returns fewer only at EOF."""
    parts: list[bytes] = []
    remaining = size
    while remaining > 0:
        chunk = stream.read(remaining)
        if not chunk:
            break
        parts.append(chunk)
        remaining -= len(chunk)
    return b"".join(parts)


def iter_segments(stream: BinaryIO, segment_size: int = SEGMENT_SIZE) -> Iterator[Segment]:
    """Yield consecutive segments of `segment_size` bytes; only the last may be shorter.

    One segment of lookahead is kept so the final segment can be flagged `is_last`.
    An empty stream yields a single empty segment, so every file has >= 1 segment
    and its end is always authenticated.
    """
    if segment_size <= 0:
        raise ValueError("segment_size must be positive")
    index = 0
    current = _read_exact(stream, segment_size)
    while True:
        nxt = _read_exact(stream, segment_size) if len(current) == segment_size else b""
        if not nxt:
            yield Segment(index=index, data=current, is_last=True)
            return
        yield Segment(index=index, data=current, is_last=False)
        index += 1
        current = nxt
