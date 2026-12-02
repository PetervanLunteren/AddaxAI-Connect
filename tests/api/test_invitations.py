"""Tests for create_invitation, the one place a pending invitation is made."""
import os
import sys
from datetime import datetime, timedelta, timezone

_api = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "services", "api")
)
if _api not in sys.path:
    sys.path.insert(0, _api)

from auth.invitations import INVITATION_DAYS, create_invitation


class FakeDb:
    def __init__(self):
        self.added = []

    def add(self, row):
        self.added.append(row)


def test_project_invitation_carries_role_scope_token_and_expiry():
    db = FakeDb()
    before = datetime.now(timezone.utc)

    invitation = create_invitation(
        db,
        email="new@example.org",
        role="project-viewer",
        invited_by_user_id=7,
        project_id=3,
        site_ids=[11, 12],
    )

    assert db.added == [invitation]
    assert invitation.email == "new@example.org"
    assert invitation.role == "project-viewer"
    assert invitation.invited_by_user_id == 7
    assert invitation.project_id == 3
    assert invitation.site_ids == [11, 12]
    assert invitation.used is False
    # The token must fit the 64-character column.
    assert 32 <= len(invitation.token) <= 64
    lifetime = invitation.expires_at - before
    assert timedelta(days=INVITATION_DAYS) <= lifetime < timedelta(days=INVITATION_DAYS, minutes=1)


def test_server_admin_invitation_has_no_project():
    invitation = create_invitation(
        FakeDb(), email="admin@example.org", role="server-admin", invited_by_user_id=1,
    )

    assert invitation.project_id is None
    assert invitation.site_ids is None


def test_every_invitation_gets_its_own_token():
    db = FakeDb()
    tokens = {
        create_invitation(db, email=f"u{i}@example.org", role="server-admin", invited_by_user_id=1).token
        for i in range(20)
    }

    assert len(tokens) == 20
