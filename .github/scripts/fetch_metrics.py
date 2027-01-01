"""Save the usage number GitHub does not keep, as a CSV file in metrics/.

Run by the "Metrics" workflow every week. It adds one row to
``metrics/version_downloads.csv``: how often the VERSION file of a release
was downloaded, summed over all releases. Every running server downloads it
once a day (services/notifications/latest_release.py), so the growth between
two rows, divided by the days between them, is the number of live servers.
The row holds that number too, so nobody has to work it out. GitHub only
has the running total, no history.

Standard library only. ``GITHUB_REPOSITORY`` and ``GITHUB_TOKEN`` come from
GitHub Actions. See "Usage numbers" in DEVELOPERS.md.
"""
from __future__ import annotations

import csv
import json
import os
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

METRICS_DIR = Path("metrics")
DOWNLOADS_CSV = METRICS_DIR / "version_downloads.csv"
DOWNLOADS_FIELDS = ["date", "downloads_total", "live_servers"]

# The file the servers download. Another file on a release is not a server.
COUNTED_ASSET = "VERSION"
API_ROOT = "https://api.github.com"
PER_PAGE = 100


def total_downloads(releases: list[dict]) -> int:
    """Downloads of the VERSION file, summed over all releases. The servers
    always download from the latest release, so only the sum means something."""
    return sum(
        asset["download_count"]
        for release in releases
        for asset in release["assets"]
        if asset["name"] == COUNTED_ASSET
    )


def add_row(rows: list[dict], today: str, total: int) -> list[dict]:
    """The rows with the one of today added, or replaced when this is a second
    run on the same day.

    ``live_servers`` is the growth of the total since the row before, divided
    by the days between the two: each server downloads once a day. One
    decimal, because it is an average over those days. Empty on the first row,
    which has nothing to compare with.
    """
    earlier = [row for row in rows if row["date"] != today]
    live_servers = ""
    if earlier:
        previous = earlier[-1]
        days = (date.fromisoformat(today) - date.fromisoformat(previous["date"])).days
        live_servers = f"{(total - int(previous['downloads_total'])) / days:.1f}"
    return earlier + [{"date": today, "downloads_total": total, "live_servers": live_servers}]


def get(path: str, token: str) -> dict | list:
    request = urllib.request.Request(f"{API_ROOT}{path}", headers={
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "addaxai-connect-metrics",
    })
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def fetch_releases(repo: str, token: str) -> list[dict]:
    """Every release of the repo, page by page."""
    releases: list[dict] = []
    page = 1
    while True:
        batch = get(f"/repos/{repo}/releases?per_page={PER_PAGE}&page={page}", token)
        releases.extend(batch)
        if len(batch) < PER_PAGE:
            return releases
        page += 1


def read_rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="") as file:
        return list(csv.DictReader(file))


def write_rows(path: Path, fields: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    repo = os.environ["GITHUB_REPOSITORY"]
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    total = total_downloads(fetch_releases(repo, os.environ["GITHUB_TOKEN"]))
    rows = add_row(read_rows(DOWNLOADS_CSV), today, total)
    write_rows(DOWNLOADS_CSV, DOWNLOADS_FIELDS, rows)
    print(f"{today}: {total} downloads of {COUNTED_ASSET} in total, "
          f"live servers {rows[-1]['live_servers'] or 'not known yet'}")


if __name__ == "__main__":
    main()
