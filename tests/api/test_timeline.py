"""Tests for the deployment-timeline helper.

Pure-Python tests for the small helpers, plus a compile-asserting
integration check on `get_deployment_timeline`. A FakeSession compiles
each query against the postgres dialect (catches missing-select_from /
JOIN-inference bugs at test time) and returns empty rows so the
python-side aggregation runs.
"""
from __future__ import annotations

import os
import sys
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy.dialects import postgresql

_api = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "services", "api"))
if _api not in sys.path:
    sys.path.insert(0, _api)

from utils.camera_recency import CameraRecency  # noqa: E402
from utils.timeline import _site_status, get_deployment_timeline  # noqa: E402


class _FakeResult:
    def __init__(self, rows=None):
        self._rows = rows or []

    def all(self):
        return list(self._rows)


class _CompileAssertingSession:
    """Compiles each query against the postgres dialect to catch
    JOIN-inference / missing-select_from issues at test time, while
    returning empty rows so the downstream python aggregation still runs.
    """

    def __init__(self) -> None:
        self.compiled_queries: list[str] = []

    async def execute(self, query, params=None):
        compiled = query.compile(
            dialect=postgresql.dialect(),
            compile_kwargs={"literal_binds": False},
        )
        self.compiled_queries.append(str(compiled))
        return _FakeResult()


class TestTimelineQueryCompiles:
    @pytest.mark.asyncio
    async def test_timeline_queries_compile(self):
        db = _CompileAssertingSession()
        payload = await get_deployment_timeline(
            db=db,  # type: ignore[arg-type]
            project_ids=[1],
            site_ids=[10, 11, 12],
            date_from=date(2024, 1, 1),
            date_to=date(2024, 12, 31),
            today=date(2024, 6, 1),
        )
        # The new flow issues at most one CDP query. The daily-counts and
        # last-reported queries are skipped because the empty CDP result
        # gives us no camera ids to follow up on.
        assert len(db.compiled_queries) == 1
        sql_lower = db.compiled_queries[0].lower()
        assert "deployments" in sql_lower
        # Empty CDP rows short-circuit to an empty payload with the new fields.
        assert payload["sites"] == []
        assert payload["concurrent_cameras"] == []
        assert payload["heatmap"] == []
        assert payload["cdp_transitions"] == []
        assert payload["metrics"]["site_count"] == 0
        assert payload["metrics"]["max_concurrent_cameras"] == 0

    @pytest.mark.asyncio
    async def test_empty_project_ids_skips_db(self):
        db = _CompileAssertingSession()
        payload = await get_deployment_timeline(
            db=db,  # type: ignore[arg-type]
            project_ids=[],
        )
        assert db.compiled_queries == []
        assert payload["sites"] == []
        assert payload["heatmap"] == []
        assert payload["cdp_transitions"] == []
        assert payload["metrics"]["site_count"] == 0


def _heard(**ago) -> datetime:
    return datetime.now(timezone.utc) - timedelta(**ago)


class TestSiteStatus:
    """A site row takes the status of its liveliest camera. A retired camera
    left on purpose: it never makes a row silent, and never makes it alive."""

    def test_only_retired_cameras_is_retired(self):
        recency = CameraRecency(last_image_arrival={1: _heard(hours=1), 2: _heard(days=200)})
        assert _site_status({1, 2}, {1, 2}, recency) == 'retired'

    def test_retired_camera_does_not_make_a_silent_site_alive(self):
        recency = CameraRecency(last_image_arrival={1: _heard(hours=1), 2: _heard(days=30)})
        assert _site_status({1, 2}, {1}, recency) == 'inactive'

    def test_retired_camera_does_not_make_a_live_site_silent(self):
        recency = CameraRecency(last_image_arrival={1: _heard(days=200), 2: _heard(hours=1)})
        assert _site_status({1, 2}, {1}, recency) == 'active'

    def test_no_retired_cameras_reads_last_contact(self):
        recency = CameraRecency(last_report_arrival={1: _heard(days=30)}, last_image_arrival={2: _heard(hours=1)})
        assert _site_status({1, 2}, set(), recency) == 'active'
        assert _site_status({1}, set(), recency) == 'inactive'
        assert _site_status({3}, set(), recency) == 'never_reported'
