"""Save the usage numbers GitHub does not keep, as CSV files in metrics/.

Run by the "Metrics" workflow every week. Two files:

- ``metrics/version_downloads.csv``, one row per run: how often the VERSION
  file of a release was downloaded, summed over all releases. Every running
  server downloads it once a day (services/notifications/latest_release.py),
  so the growth between two rows, divided by the days between them, is the
  number of live servers. GitHub only has the running total, no history.
- ``metrics/traffic.csv``, one row per day: views and clones of the repo.
  GitHub keeps 14 days, so a weekly run sees every day twice. A day that is
  already in the file is replaced, because the newest day is never complete.

Standard library only. ``GITHUB_REPOSITORY`` and ``GITHUB_TOKEN`` come from
GitHub Actions. ``TRAFFIC_TOKEN`` is a personal token with "Administration:
read", because the workflow's own token may not read traffic. See "Usage
numbers" in DEVELOPERS.md.
"""
from __future__ import annotations

import csv
import json
import os
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

METRICS_DIR = Path("metrics")
DOWNLOADS_CSV = METRICS_DIR / "version_downloads.csv"
TRAFFIC_CSV = METRICS_DIR / "traffic.csv"
DOWNLOADS_FIELDS = ["date", "downloads_total"]
TRAFFIC_FIELDS = ["date", "views_total", "views_unique", "clones_total", "clones_unique"]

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


def merge_traffic(rows: list[dict], views: list[dict], clones: list[dict]) -> list[dict]:
    """The traffic rows with the days GitHub just gave added or replaced,
    sorted by date. ``views`` and ``clones`` are the day lists of the API."""
    by_date = {row["date"]: dict(row) for row in rows}
    for kind, days in (("views", views), ("clones", clones)):
        for day in days:
            date = day["timestamp"][:10]
            row = by_date.setdefault(date, dict.fromkeys(TRAFFIC_FIELDS, 0) | {"date": date})
            row[f"{kind}_total"] = day["count"]
            row[f"{kind}_unique"] = day["uniques"]
    return [by_date[date] for date in sorted(by_date)]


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
    downloads = [row for row in read_rows(DOWNLOADS_CSV) if row["date"] != today]
    downloads.append({"date": today, "downloads_total": total})
    write_rows(DOWNLOADS_CSV, DOWNLOADS_FIELDS, downloads)
    print(f"{today}: {total} downloads of {COUNTED_ASSET} in total")

    traffic_token = os.environ["TRAFFIC_TOKEN"]
    views = get(f"/repos/{repo}/traffic/views", traffic_token)["views"]
    clones = get(f"/repos/{repo}/traffic/clones", traffic_token)["clones"]
    write_rows(TRAFFIC_CSV, TRAFFIC_FIELDS, merge_traffic(read_rows(TRAFFIC_CSV), views, clones))
    print(f"{today}: traffic of {len(views)} days with views, {len(clones)} with clones")


if __name__ == "__main__":
    main()
