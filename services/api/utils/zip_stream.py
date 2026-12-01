"""
Write a zip while it is being sent.

`stream_zip` turns members into the bytes of a zip, one member at a time, so
a zip of any size costs the memory of one member. The standard `zipfile`
does the work: given an object it can only write to, it puts each member's
size and checksum after the data (a data descriptor) and switches to ZIP64
by itself past 4 GB or 65,535 members.

Members are stored, not compressed. This is for photos, and a JPEG does not
get smaller.
"""
import zipfile
from datetime import datetime
from typing import Iterable, Iterator, Optional, Tuple

# Path in the zip, the file's bytes, and the time the file shows (None: now).
ZipMember = Tuple[str, bytes, Optional[datetime]]


class _Chunks:
    """What zipfile writes to: it only collects what is written."""

    def __init__(self) -> None:
        self.parts: list[bytes] = []

    def write(self, data: bytes) -> int:
        self.parts.append(data)
        return len(data)

    def flush(self) -> None:
        pass


def _zip_time(moment: Optional[datetime]) -> tuple:
    """A zip holds dates from 1980 to 2107 only."""
    if moment is None or not 1980 <= moment.year <= 2107:
        moment = datetime.now()
    return moment.timetuple()[:6]


def stream_zip(members: Iterable[ZipMember]) -> Iterator[bytes]:
    """Yield the bytes of a zip of `members`, asking for one member at a time."""
    sink = _Chunks()
    with zipfile.ZipFile(sink, "w", zipfile.ZIP_STORED) as archive:
        for path, data, modified in members:
            info = zipfile.ZipInfo(path, date_time=_zip_time(modified))
            # A plain readable file; without this some tools unpack it unreadable.
            info.external_attr = 0o644 << 16
            archive.writestr(info, data)
            yield from sink.parts
            sink.parts.clear()
    # Closing the archive wrote its list of members.
    yield from sink.parts
