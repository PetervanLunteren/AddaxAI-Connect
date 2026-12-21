"""
The activity log: who did what, and when.

A write route calls record_activity just before its commit, so the line is
saved with the change or not at all. An update route takes a snapshot of the
row first and records what differs afterwards:

    before = snapshot(site)
    ...the handler changes the site...
    await record_activity(db, user, "site.update", project_id=project_id,
                          target=site.name, details=changed(before, site))

record_activity writes nothing when details holds an empty "changes", so an
update that changed nothing leaves no line. An action on many things passes
their names instead of a target.

Only actions of people and API keys are logged, never the work of the
pipeline. tests/api/test_activity_guard.py fails when a write route neither
records nor is on its list of routes that are left out.
"""
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any, Iterable, Optional

from sqlalchemy import inspect as sa_inspect
from sqlalchemy.ext.asyncio import AsyncSession

from shared.models import ActivityEvent, Project

# Every action the log knows, as group.what. The group is the type filter of
# the page. The sentence of each is in the front end (lib/activity-texts.ts).
ACTIONS = frozenset({
    "verification.save", "verification.remove",
    "photo.hide", "photo.unhide", "photo.delete", "photo.flag", "photo.unflag", "photo.tags", "photo.notes",
    "camera.create", "camera.update", "camera.delete", "camera.retire", "camera.import",
    "camera.tags_add", "camera.tags_remove", "camera.sim_expiry", "camera.notes",
    "camera.reference_add", "camera.reference_delete",
    "site.create", "site.update", "site.delete", "site.merge", "site.import",
    "site.tags_add", "site.tags_remove", "site.tag_rename", "site.tag_delete",
    "site.notes", "site.habitat",
    "site.group_create", "site.group_rename", "site.group_delete", "site.group_sites",
    "deployment.statement_add", "deployment.statement_remove", "deployment.check", "deployment.uncheck", "deployment.not_moved",
    "service.visits_add", "service.visits_delete", "service.tasks_plan", "service.task_update",
    "service.tasks_assign", "service.tasks_cancel", "service.tasks_complete",
    "project.create", "project.update", "project.delete", "project.taxonomy",
    "project.image_add", "project.image_delete", "project.document_add", "project.document_delete",
    "member.add", "member.invite", "member.join", "member.role", "member.remove",
    "member.invitation_update", "member.invitation_cancel", "member.two_factor_reset",
    "member.server_admin_add", "member.server_admin_remove",
    "server.settings", "server.telegram_set", "server.telegram_remove",
    "server.rejected_delete", "server.rejected_reprocess", "server.upload_file_delete",
    "integration.configure", "integration.remove", "integration.key_create", "integration.key_revoke",
    "upload.create", "upload.finalize", "upload.cancel", "upload.photos_delete", "upload.discard",
})
GROUPS = frozenset(action.split(".")[0] for action in ACTIONS)

# Columns that change by themselves and say nothing about what a person did.
_NOT_COMPARED = frozenset({"created_at", "updated_at"})

# Fields whose value the log never holds, wherever they are: it only says
# that they changed. One list for every table and integration config.
SECRET_FIELDS = frozenset({"api_key", "password", "token", "bot_token", "key_hash", "totp_secret"})

# How many names a line of a bulk action keeps. The count is always the full number.
MAX_NAMES = 100

# Between the names of one line. Not a comma: a site is often named after
# its coordinates, "Site at 52.3748, 4.6019".
NAME_SEPARATOR = "; "


def _plain(value: Any) -> Any:
    """A value as JSON can hold it."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_plain(item) for item in value]
    return str(value)


def snapshot(row: Any) -> dict:
    """The column values of a row as they are in memory now. A column that
    is not loaded is left out, so this never goes to the database."""
    state = sa_inspect(row)
    return {
        column.key: _plain(state.dict[column.key])
        for column in state.mapper.column_attrs
        if column.key in state.dict and column.key not in _NOT_COMPARED
    }


def changes(before: dict, after: dict) -> dict:
    """The fields that differ, as {"changes": {field: [old, new]}}. A field
    in SECRET_FIELDS is listed with None: it changed, and the log never
    holds its value. A dict (a JSON column, an integration config) is
    compared field by field, so a secret inside it stays out too."""
    differing = {}
    for field in before.keys() | after.keys():
        old, new = before.get(field), after.get(field)
        if old == new:
            continue
        if isinstance(old, dict) and isinstance(new, dict) and (old.keys() | new.keys()) & SECRET_FIELDS:
            for key, pair in changes(old, new)["changes"].items():
                differing[f"{field}.{key}"] = pair
        else:
            differing[field] = None if field in SECRET_FIELDS else [old, new]
    return {"changes": dict(sorted(differing.items()))}


def changed(before: dict, row: Any) -> dict:
    """What differs between an earlier snapshot of a row and the row now."""
    return changes(before, snapshot(row))


async def record_activity(
    db: AsyncSession,
    actor: Any,
    action: str,
    *,
    project_id: Optional[int] = None,
    target: Optional[str] = None,
    names: Optional[Iterable[str]] = None,
    count: Optional[int] = None,
    details: Optional[dict] = None,
) -> None:
    """
    Add one line to the activity log, in the session of the caller. Does not
    commit: the line is saved by the commit that saves the change.

    actor is the User, or the ApiKey of a call on the public API. project_id
    None is a server event.

    An action on one thing names it with target. An action on many things
    passes names: the line keeps the first MAX_NAMES in one text, so the
    search finds them, and the full count. Pass count when names is not all
    of them. No names, no line: nothing was touched.

    Nothing is written either when details holds an empty "changes".
    """
    if action not in ACTIONS:
        raise ValueError(f"Unknown activity action {action!r}, add it to ACTIONS")
    if details is not None and details.get("changes") == {}:
        return
    if names is not None:
        every = [str(name) for name in names]
        if not every:
            return
        target = NAME_SEPARATOR.join(every[:MAX_NAMES])
        details = {"count": len(every) if count is None else count, **(details or {})}

    project_name = None
    if project_id is not None:
        project = await db.get(Project, project_id)
        project_name = project.name if project is not None else None

    is_user = hasattr(actor, "email")
    db.add(ActivityEvent(
        actor_user_id=actor.id if is_user else None,
        actor_label=actor.email if is_user else actor.name,
        project_id=project_id,
        project_name=project_name,
        action=action,
        target_label=target,
        details=_plain(details) if details is not None else None,
    ))


async def record_per_project(
    db: AsyncSession, actor: Any, action: str, named: Iterable[tuple[Optional[int], str]],
    details: Optional[dict] = None,
) -> None:
    """One line per project for an action on things of several projects.
    named holds the project and the name of each thing. A thing without a
    project lands on a server line."""
    by_project: dict = {}
    for project_id, name in named:
        by_project.setdefault(project_id, []).append(name)
    for project_id, names in by_project.items():
        await record_activity(db, actor, action, project_id=project_id, names=names, details=details)
