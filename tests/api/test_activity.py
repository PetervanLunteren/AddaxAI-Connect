"""The helpers of the activity log (services/api/utils/activity.py).

What a line holds is decided here: the fields that differ with their old and
new value, never the value of a secret, and nothing at all when nothing
changed. Writing and reading lines is in tests/db_api/test_activity_log.py.
"""
import os
import sys
from datetime import date, datetime, timezone
from decimal import Decimal

_api = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "services", "api"))
if _api not in sys.path:
    sys.path.insert(0, _api)

from shared.models import Project, Site
from utils.activity import ACTIONS, GROUPS, MAX_NAMES, NO_CHANGES, changed, changes, listed, snapshot


def test_only_the_fields_that_differ_are_kept():
    before = {"name": "Griend", "blur_people": True, "independence_interval_minutes": 30}
    after = {"name": "Griend", "blur_people": False, "independence_interval_minutes": 60}

    assert changes(before, after) == {"changes": {
        "blur_people": [True, False],
        "independence_interval_minutes": [30, 60],
    }}


def test_nothing_differs_is_no_changes():
    same = {"name": "Griend"}
    assert changes(same, dict(same)) == NO_CHANGES


def test_a_secret_field_is_named_without_its_value():
    result = changes({"api_key": "old-secret", "url": "a"}, {"api_key": "new-secret", "url": "b"})

    assert result == {"changes": {"api_key": None, "url": ["a", "b"]}}
    assert "secret" not in str(result)


def test_a_secret_inside_a_config_is_named_without_its_value():
    before = {"config": {"username": "fleur", "password": "old-secret", "group_id": 1}}
    after = {"config": {"username": "fleur", "password": "new-secret", "group_id": 2}}

    result = changes(before, after)

    assert result == {"changes": {"config.group_id": [1, 2], "config.password": None}}
    assert "secret" not in str(result)


def test_a_secret_that_did_not_change_is_not_listed():
    assert changes({"api_key": "same"}, {"api_key": "same"}) == NO_CHANGES


def test_a_field_that_is_gone_counts_as_changed():
    assert changes({"group_name": "North"}, {}) == {"changes": {"group_name": ["North", None]}}


def test_a_snapshot_holds_what_json_can_hold():
    site = Site(name="Dune", notes=None, tags=["north", "wet"])
    project = Project(
        name="Griend",
        classification_thresholds={"default": Decimal("0.5"), "overrides": {}},
        created_at=datetime(2026, 3, 1, tzinfo=timezone.utc),
    )

    assert snapshot(site) == {"name": "Dune", "notes": None, "tags": ["north", "wet"]}
    # created_at and updated_at change by themselves and are never compared.
    assert snapshot(project) == {"name": "Griend", "classification_thresholds": {"default": 0.5, "overrides": {}}}


def test_changed_compares_a_row_with_its_earlier_snapshot():
    site = Site(name="Dune", notes="wet")
    before = snapshot(site)

    site.name = "Dune north"

    assert changed(before, site) == {"changes": {"name": ["Dune", "Dune north"]}}


def test_a_date_is_written_as_text():
    assert changes({"sim": None}, {"sim": date(2027, 1, 31).isoformat()}) == {"changes": {"sim": [None, "2027-01-31"]}}


def test_a_bulk_action_keeps_the_full_count_and_the_first_names():
    many = [f"IMG_{n:04}.JPG" for n in range(MAX_NAMES + 50)]

    target, details = listed(many)

    assert details == {"count": MAX_NAMES + 50}
    assert target.split(", ") == many[:MAX_NAMES]


def test_every_action_is_group_dot_what():
    for action in ACTIONS:
        group, _, what = action.partition(".")
        assert group and what and "." not in what, action
    assert "verification" in GROUPS
