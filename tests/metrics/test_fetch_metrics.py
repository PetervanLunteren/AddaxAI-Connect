"""
The weekly snapshot of the usage numbers (.github/scripts/fetch_metrics.py).

Only the two decisions are tested: what counts as a server download, and how
the days GitHub gives land in the traffic file.
"""
import os
import sys

_scripts = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".github", "scripts"))
if _scripts not in sys.path:
    sys.path.insert(0, _scripts)

import fetch_metrics  # noqa: E402


def release(**assets):
    return {"assets": [{"name": name, "download_count": count} for name, count in assets.items()]}


def day(date, count, uniques):
    return {"timestamp": f"{date}T00:00:00Z", "count": count, "uniques": uniques}


def test_only_the_version_file_counts_over_all_releases():
    releases = [
        release(VERSION=70),
        release(VERSION=30, **{"notes.pdf": 500}),
        release(),   # a release from before the file was attached
    ]
    assert fetch_metrics.total_downloads(releases) == 100


def test_a_new_day_is_added_and_a_known_day_is_replaced():
    rows = [
        {"date": "2026-12-27", "views_total": "5", "views_unique": "2", "clones_total": "1", "clones_unique": "1"},
        {"date": "2026-12-28", "views_total": "3", "views_unique": "1", "clones_total": "0", "clones_unique": "0"},
    ]
    merged = fetch_metrics.merge_traffic(
        rows,
        views=[day("2026-12-28", 9, 4), day("2026-12-29", 2, 2)],
        clones=[day("2026-12-28", 6, 3)],
    )
    assert merged == [
        rows[0],   # older than what GitHub gave, kept as it was
        {"date": "2026-12-28", "views_total": 9, "views_unique": 4, "clones_total": 6, "clones_unique": 3},
        {"date": "2026-12-29", "views_total": 2, "views_unique": 2, "clones_total": 0, "clones_unique": 0},
    ]


def test_the_files_round_trip(tmp_path):
    path = tmp_path / "metrics" / "traffic.csv"
    rows = fetch_metrics.merge_traffic([], [day("2026-12-29", 2, 1)], [])
    fetch_metrics.write_rows(path, fetch_metrics.TRAFFIC_FIELDS, rows)
    again = fetch_metrics.merge_traffic(fetch_metrics.read_rows(path), [], [day("2026-12-29", 7, 3)])
    assert again == [
        {"date": "2026-12-29", "views_total": "2", "views_unique": "1", "clones_total": 7, "clones_unique": 3},
    ]
