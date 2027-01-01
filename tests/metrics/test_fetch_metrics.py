"""
The weekly snapshot of the usage number (.github/scripts/fetch_metrics.py).

Tested: what counts as a server download, how the number of live servers
follows from two rows, and that the file reads back as it was written.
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


def row(date, total, live_servers=""):
    return {"date": date, "downloads_total": total, "live_servers": live_servers}


def test_the_first_row_has_no_live_servers():
    # Nothing to compare with. The total of the first row is only a start.
    assert fetch_metrics.add_row([], "2027-01-01", 7) == [row("2027-01-01", 7)]


def test_live_servers_is_the_growth_per_day():
    # 63 more downloads in 7 days: 9 servers, each downloading once a day
    rows = fetch_metrics.add_row([row("2027-01-01", "7")], "2027-01-08", 70)
    assert rows[-1] == row("2027-01-08", 70, "9.0")


def test_the_start_value_does_not_matter():
    # Only the growth counts, so the 7 test downloads of the start drop out
    low = fetch_metrics.add_row([row("2027-01-01", "0")], "2027-01-08", 63)
    high = fetch_metrics.add_row([row("2027-01-01", "7")], "2027-01-08", 70)
    assert low[-1]["live_servers"] == high[-1]["live_servers"] == "9.0"


def test_live_servers_is_an_average_with_one_decimal():
    rows = fetch_metrics.add_row([row("2027-01-04", "10")], "2027-01-11", 71)
    assert rows[-1]["live_servers"] == "8.7"


def test_a_skipped_week_is_spread_over_all_its_days():
    rows = fetch_metrics.add_row([row("2027-01-04", "10")], "2027-01-18", 136)
    assert rows[-1]["live_servers"] == "9.0"


def test_a_second_run_on_the_same_day_replaces_the_row():
    # Still compared with the row before, never with the row it replaces
    rows = [row("2027-01-04", "10"), row("2027-01-11", "73", "9.0")]
    assert fetch_metrics.add_row(rows, "2027-01-11", 80) == [
        rows[0],
        row("2027-01-11", 80, "10.0"),
    ]


def test_a_row_from_before_the_column_existed_is_a_start(tmp_path):
    path = tmp_path / "metrics" / "version_downloads.csv"
    path.parent.mkdir()
    path.write_text("date,downloads_total\n2027-01-01,7\n")
    rows = fetch_metrics.add_row(fetch_metrics.read_rows(path), "2027-01-04", 10)
    fetch_metrics.write_rows(path, fetch_metrics.DOWNLOADS_FIELDS, rows)
    assert path.read_text().splitlines() == [
        "date,downloads_total,live_servers",
        "2027-01-01,7,",
        "2027-01-04,10,1.0",
    ]


def test_the_file_round_trips(tmp_path):
    path = tmp_path / "metrics" / "version_downloads.csv"
    rows = [row("2026-12-28", "70"), row("2027-01-04", "119", "7.0")]
    fetch_metrics.write_rows(path, fetch_metrics.DOWNLOADS_FIELDS, rows)
    assert fetch_metrics.read_rows(path) == rows


def test_a_file_that_is_not_there_yet_has_no_rows(tmp_path):
    assert fetch_metrics.read_rows(tmp_path / "metrics" / "version_downloads.csv") == []
