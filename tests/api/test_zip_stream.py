"""
A zip written while it is sent (services/api/utils/zip_stream.py).

The photo download streams its zip, so the server never holds more than one
photo of it. These tests read the stream back as an ordinary zip, and check
that it really is made one member at a time.
"""
import io
import os
import sys
import zipfile
from datetime import datetime

_api = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "services", "api"))
if _api not in sys.path:
    sys.path.insert(0, _api)

from utils.zip_stream import stream_zip


def _read_back(chunks) -> zipfile.ZipFile:
    return zipfile.ZipFile(io.BytesIO(b"".join(chunks)))


def test_the_stream_is_a_valid_zip():
    members = [
        ("Pond/a.JPG", b"first photo", None),
        ("Ridge/b.JPG", b"second photo" * 1000, None),
    ]

    archive = _read_back(stream_zip(members))

    assert archive.testzip() is None
    assert archive.namelist() == ["Pond/a.JPG", "Ridge/b.JPG"]
    assert archive.read("Ridge/b.JPG") == b"second photo" * 1000


def test_names_with_accents_survive():
    archive = _read_back(stream_zip([("Vallées/a.JPG", b"x", None)]))

    assert archive.namelist() == ["Vallées/a.JPG"]


def test_a_file_shows_the_time_its_photo_was_taken():
    taken = datetime(2026, 9, 2, 10, 0, 1)

    archive = _read_back(stream_zip([("a.JPG", b"x", taken)]))

    # Zip times count in steps of two seconds.
    assert archive.getinfo("a.JPG").date_time == (2026, 9, 2, 10, 0, 0)


def test_a_time_a_zip_cannot_hold_does_not_break_the_download():
    # A camera with a dead clock battery says 1970.
    archive = _read_back(stream_zip([("a.JPG", b"x", datetime(1970, 1, 1))]))

    assert archive.read("a.JPG") == b"x"


def test_one_member_at_a_time():
    # The point of streaming: a member is only asked for once everything
    # before it has been handed over, and no chunk is bigger than a member.
    asked = []

    def members():
        for number in range(5):
            asked.append(number)
            yield f"{number}.JPG", bytes(1000), None

    stream = stream_zip(members())
    first = next(stream)

    assert asked == [0]
    assert len(first) <= 1000
    rest = list(stream)
    assert asked == [0, 1, 2, 3, 4]
    assert max(len(chunk) for chunk in rest) <= 1000


def test_more_members_than_a_plain_zip_can_count():
    # Past 65,535 members a zip needs its 64-bit format.
    members = ((f"{number}.JPG", b"x", None) for number in range(66000))

    archive = _read_back(stream_zip(members))

    assert len(archive.namelist()) == 66000


def test_an_empty_selection_is_still_a_zip():
    assert _read_back(stream_zip([])).namelist() == []
