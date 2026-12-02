"""Making a pending invitation, the same way for a project and for a server admin."""
import secrets
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from shared.models import UserInvitation

# How long a registration link works. The invitation emails print it.
INVITATION_DAYS = 7


def create_invitation(
    db: AsyncSession,
    *,
    email: str,
    role: str,
    invited_by_user_id: int,
    project_id: Optional[int] = None,
    site_ids: Optional[List[int]] = None,
) -> UserInvitation:
    """Add a pending invitation with a fresh token to the session.

    The caller checks first that the email may be invited, and commits.
    project_id stays None for a server admin.
    """
    invitation = UserInvitation(
        email=email,
        invited_by_user_id=invited_by_user_id,
        project_id=project_id,
        role=role,
        site_ids=site_ids,
        token=secrets.token_urlsafe(32),
        expires_at=datetime.now(timezone.utc) + timedelta(days=INVITATION_DAYS),
        used=False,
    )
    db.add(invitation)
    return invitation


def invitation_message(email: str, email_sent: bool) -> str:
    """What the admin reads after inviting an address."""
    if email_sent:
        return f"Invitation sent to {email}."
    return (
        "Invitation created, but the email could not be sent. "
        "Cancel the invitation and add the address again to send it once more."
    )


def told_by_email_message(done: str, email_sent: bool) -> str:
    """What the admin reads after a change to an existing user, who gets an
    email about it. `done` is the change without a full stop."""
    if email_sent:
        return f"{done}."
    return f"{done}, but the email to tell them could not be sent."
