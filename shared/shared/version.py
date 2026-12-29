"""The version this code is, from the VERSION file of the repo.

Its own module, so code can import it as `shared.version` wherever the
other shared modules import.
"""
import re
from pathlib import Path
from typing import Optional, Tuple

# Redis key of the tag of the latest release. The notifications worker writes
# it once a day (services/notifications/latest_release.py) and the API reads
# it for the "update available" line (services/api/utils/latest_release.py).
LATEST_RELEASE_KEY = "latest-release-tag"


def parse_release(version: str) -> Optional[Tuple[int, int, int]]:
    """(0, 26, 1) of "v0.26.1", or None for anything that is not a release
    version, like the "v0.0.0-dev" of a build without a VERSION file."""
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", version.strip())
    return tuple(int(part) for part in match.groups()) if match else None


def _get_version() -> str:
    """Read version from VERSION file. Falls back to v0.0.0-dev."""
    paths = [
        Path("/app/VERSION"),
        Path(__file__).resolve().parents[2] / "VERSION",
    ]
    for path in paths:
        if path.exists():
            content = path.read_text().strip()
            if content:
                return content
    return "v0.0.0-dev"


__version__ = _get_version()
