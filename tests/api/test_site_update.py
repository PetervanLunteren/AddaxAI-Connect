"""
Editing a site (PATCH /api/projects/{id}/sites/{id}): what a missing field, a
null and a text do to the notes and the habitat type.

The site panel sends null for a field the user emptied. The server once read
that as "not sent", said the site was updated and kept the old text.
"""
import asyncio
import os
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "services", "api")))

import routers.sites as sites  # noqa: E402


class _Db:
    async def commit(self):
        pass


def _update(monkeypatch, **body):
    site = SimpleNamespace(name="North ridge", habitat_type="forest", notes="boggy", tags=["wet"])

    async def site_in_project(db, project_id, site_id):
        return site

    async def build_detail(db, project_id, site_id):
        return None

    async def record_activity(*args, **kwargs):
        """The activity log is tested against a real database."""

    monkeypatch.setattr(sites, "_site_in_project", site_in_project)
    monkeypatch.setattr(sites, "_build_detail", build_detail)
    monkeypatch.setattr(sites, "record_activity", record_activity)
    monkeypatch.setattr(sites, "snapshot", lambda row: {})
    monkeypatch.setattr(sites, "changed", lambda before, row: {})
    asyncio.run(sites.update_site(4, 14, sites.UpdateSiteRequest(**body), user=None, db=_Db()))
    return site


@pytest.mark.parametrize("field", ["notes", "habitat_type"])
@pytest.mark.parametrize("sent, stored", [(None, None), ("", None), ("new text", "new text")])
def test_a_sent_field_is_saved_or_cleared(monkeypatch, field, sent, stored):
    assert getattr(_update(monkeypatch, **{field: sent}), field) == stored


def test_fields_that_are_not_sent_stay(monkeypatch):
    site = _update(monkeypatch, name="South ridge")
    assert vars(site) == dict(name="South ridge", habitat_type="forest", notes="boggy", tags=["wet"])


def test_a_site_keeps_its_name_and_tags_on_null(monkeypatch):
    site = _update(monkeypatch, name=None, tags=None)
    assert (site.name, site.tags) == ("North ridge", ["wet"])
