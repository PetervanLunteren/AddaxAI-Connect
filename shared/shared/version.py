"""The version this code is, from the VERSION file of the repo.

Its own module, so code can import it as `shared.version` wherever the
other shared modules import.
"""
from pathlib import Path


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
