"""Tests for the extension rule ingestion routes on.

Pure-FTPd renames a second IMG.JPG to IMG.JPG.1. Reading that as the
extension "1" would reject every such photo as an unsupported file.
"""
import pytest

from shared.upload_names import base_extension


@pytest.mark.parametrize("filename, extension", [
    ("IMG_0001.JPG", "jpg"),
    ("photo.jpeg", "jpeg"),
    ("DailyReport.txt", "txt"),
    ("IMG_0001.JPG.1", "jpg"),
    ("IMG_0001.JPG.12", "jpg"),
    ("DailyReport.txt.3", "txt"),
    ("archive.tar.gz", "gz"),
    ("clip.MP4", "mp4"),
    ("noextension", ""),
    ("", ""),
    # One dot and digits after it is an extension, not a rename suffix
    ("IMG.1", "1"),
])
def test_base_extension(filename, extension):
    assert base_extension(filename) == extension
