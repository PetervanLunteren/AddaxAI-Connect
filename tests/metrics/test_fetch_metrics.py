"""
The weekly snapshot of the usage number (.github/scripts/fetch_metrics.py).

Tested: what counts as a server download, and that the file reads back as it
was written.
"""
import os
import sys

_scripts = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".github", "scripts"))
if _scripts not in sys.path:
    sys.path.insert(0, _scripts)

import fetch_metrics  # noqa: E402


def release(**assets):
    return {"assets": [{"name": name, "download_count": count} for name, count in assets.items()]}


def test_only_the_version_file_counts_over_all_releases():
    releases = [
        release(VERSION=70),
        release(VERSION=30, **{"notes.pdf": 500}),
        release(),   # a release from before the file was attached
    ]
    assert fetch_metrics.total_downloads(releases) == 100


def test_the_file_round_trips(tmp_path):
    path = tmp_path / "metrics" / "version_downloads.csv"
    rows = [
        {"date": "2026-12-28", "downloads_total": "70"},
        {"date": "2027-01-04", "downloads_total": "119"},
    ]
    fetch_metrics.write_rows(path, fetch_metrics.DOWNLOADS_FIELDS, rows)
    assert fetch_metrics.read_rows(path) == rows


def test_a_file_that_is_not_there_yet_has_no_rows(tmp_path):
    assert fetch_metrics.read_rows(tmp_path / "metrics" / "version_downloads.csv") == []
