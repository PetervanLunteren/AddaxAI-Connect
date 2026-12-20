"""Every write route records what it did in the activity log, or says why not.

A route that changes something calls record_activity (utils/activity.py), in
its handler or in a function of the same file that the handler calls. A
route that does not is listed below with its reason. So a new write route
cannot be forgotten: it fails here until it does one or the other.

The second half keeps the words in step: every action code of the server
has a text in the front end (lib/activity-texts.ts).
"""
import ast
import os
import re
import sys
from pathlib import Path

_api = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "services", "api"))
if _api not in sys.path:
    sys.path.insert(0, _api)

from utils.activity import ACTIONS, GROUPS

API_ROOT = Path(_api)
TEXTS = API_ROOT.parent / "frontend" / "src" / "lib" / "activity-texts.ts"
WRITE_METHODS = {"post", "put", "patch", "delete"}
_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)

# Routes that are no action of a person on the data of a project or server.
NEVER_LOGGED = {
    "main.py::demo_login": "a login",
    "auth/routes.py::login": "a login, logins are not logged",
    "auth/routes.py::refresh": "renews a login",
    "auth/routes.py::change_password": "the user's own account",
    "auth/two_factor_routes.py::login_with_code": "a login",
    "auth/two_factor_routes.py::setup": "the user's own account",
    "auth/two_factor_routes.py::enable": "the user's own account",
    "auth/two_factor_routes.py::disable": "the user's own account",
    "routers/users.py::set_my_language": "the user's own account",
    "routers/logs.py::submit_log": "log lines of the front end",
    "routers/todo.py::post_dismiss": "hides a to-do line for one user",
    "routers/images.py::set_like": "a like changes nothing that matters later",
    "routers/devtools.py::upload_file_to_ftps": "a test tool of the dev server",
    "routers/admin.py::send_telegram_test_message": "a test send",
    "routers/integrations.py::send_test_event": "a test send",
    "routers/integrations.py::send_test_observation": "a test send",
    "routers/integrations.py::check_wildlifenl": "a test send",
    "routers/integrations.py::list_sensingclues_groups": "reads from the other platform",
    "routers/integrations.py::request_wildlifenl_code": "asks the other platform for a login code",
    "routers/notifications.py::generate_telegram_link_token": "the user's own Telegram link",
    "routers/notifications.py::unlink_telegram": "the user's own Telegram link",
    "routers/bulk_upload.py::scan_profile": "reads only",
    "routers/bulk_upload.py::check_duplicates": "reads only",
    "routers/bulk_upload.py::upload_bulk_file": "one call per file, the upload itself is logged",
    "routers/cameras.py::delete_preview": "reads only",
    "routers/deployments.py::preview_deployment": "reads only",
    "routers/image_admin.py::create_download_ticket": "a download",
}

# Routes that are not logged yet. Personal rules and preferences were left
# out of the first version on purpose; the rest still has to be done.
NOT_YET_LOGGED = {
    # Personal rules, reports, reminders and preferences.
    "routers/camera_alert_rules.py::create_alert_rule",
    "routers/camera_alert_rules.py::delete_alert_rule",
    "routers/camera_alert_rules.py::update_alert_rule",
    "routers/detection_alert_rules.py::create_detection_rule",
    "routers/detection_alert_rules.py::delete_detection_rule",
    "routers/detection_alert_rules.py::update_detection_rule",
    "routers/notifications.py::update_notification_preferences",
    "routers/reminders.py::cancel_reminder",
    "routers/reminders.py::create_reminder",
    "routers/reminders.py::update_reminder",
    "routers/scheduled_reports.py::create_scheduled_report",
    "routers/scheduled_reports.py::delete_scheduled_report",
    "routers/scheduled_reports.py::update_scheduled_report",
    "routers/theft_watch_rules.py::create_theft_watch_rule",
    "routers/theft_watch_rules.py::delete_theft_watch_rule",
    "routers/theft_watch_rules.py::update_theft_watch_rule",
    # Still to do.
    "routers/admin.py::add_server_admin",
    "routers/admin.py::cancel_invitation",
    "routers/admin.py::configure_telegram",
    "routers/admin.py::remove_server_admin",
    "routers/admin.py::reset_user_two_factor",
    "routers/admin.py::unconfigure_telegram",
    "routers/admin.py::update_project_classification_thresholds",
    "routers/admin.py::update_project_detection_threshold",
    "routers/admin.py::update_server_settings",
    "routers/api_keys.py::create_project_key",
    "routers/api_keys.py::create_server_key",
    "routers/api_keys.py::revoke_project_key",
    "routers/api_keys.py::revoke_server_key",
    "routers/bulk_upload.py::cancel_bulk_upload",
    "routers/bulk_upload.py::create_bulk_upload_job",
    "routers/bulk_upload.py::delete_bulk_upload_images",
    "routers/bulk_upload.py::discard_bulk_upload_job",
    "routers/bulk_upload.py::finalize_bulk_upload",
    "routers/camera_reference_images.py::delete_camera_reference_image",
    "routers/camera_reference_images.py::upload_camera_reference_image",
    "routers/cameras.py::bulk_add_tags",
    "routers/cameras.py::bulk_delete",
    "routers/cameras.py::bulk_remove_tags",
    "routers/cameras.py::bulk_set_notes",
    "routers/cameras.py::bulk_set_sim_expiry",
    "routers/cameras.py::create_camera",
    "routers/cameras.py::delete_camera",
    "routers/cameras.py::import_cameras_csv",
    "routers/cameras.py::update_camera",
    "routers/deployments.py::not_moved",
    "routers/deployments.py::remove_statement",
    "routers/deployments.py::set_checked",
    "routers/deployments.py::set_deployment",
    "routers/image_admin.py::bulk_delete_images",
    "routers/image_admin.py::bulk_hide_images",
    "routers/image_admin.py::bulk_unhide_images",
    "routers/images.py::save_verification",
    "routers/images.py::set_image_notes",
    "routers/images.py::set_image_tags",
    "routers/images.py::set_needs_review",
    "routers/ingestion_monitoring.py::delete_rejected_files",
    "routers/ingestion_monitoring.py::delete_upload_file",
    "routers/ingestion_monitoring.py::reprocess_rejected_files",
    "routers/integrations.py::configure_earthranger",
    "routers/integrations.py::configure_sensingclues",
    "routers/integrations.py::configure_wildlifenl",
    "routers/integrations.py::remove_integration",
    "routers/project_documents.py::delete_document",
    "routers/project_documents.py::upload_document",
    "routers/project_images.py::delete_project_image",
    "routers/project_images.py::upload_project_image",
    "routers/project_taxonomy.py::upload_project_taxonomy",
    "routers/projects.py::add_project_user_by_email",
    "routers/projects.py::cancel_project_invitation",
    "routers/projects.py::create_project",
    "routers/projects.py::delete_project",
    "routers/projects.py::remove_user_from_project",
    "routers/projects.py::reset_project_user_two_factor",
    "routers/projects.py::update_project",
    "routers/projects.py::update_project_invitation",
    "routers/projects.py::update_project_user_role",
    "routers/service.py::assign_tasks",
    "routers/service.py::cancel_tasks",
    "routers/service.py::complete_tasks",
    "routers/service.py::delete_visits",
    "routers/service.py::log_visits",
    "routers/service.py::plan_tasks",
    "routers/service.py::update_task",
    "routers/site_groups.py::create_site_group",
    "routers/site_groups.py::delete_site_group",
    "routers/site_groups.py::rename_site_group",
    "routers/site_groups.py::set_group_sites",
    "routers/sites.py::bulk_add_tags",
    "routers/sites.py::bulk_remove_tags",
    "routers/sites.py::bulk_set_habitat",
    "routers/sites.py::bulk_set_notes",
    "routers/sites.py::create_site",
    "routers/sites.py::delete_site",
    "routers/sites.py::delete_site_tag",
    "routers/sites.py::import_sites_csv",
    "routers/sites.py::merge_site",
    "routers/sites.py::rename_site_tag",
    "routers/sites.py::update_site",
    "v1.py::add_cameras",
}


def _name(node: ast.AST) -> str | None:
    """`foo` for both `foo(...)` and `module.foo(...)`."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _is_write_route(function: ast.AST) -> bool:
    return any(
        isinstance(decorator, ast.Call)
        and isinstance(decorator.func, ast.Attribute)
        and decorator.func.attr in WRITE_METHODS
        for decorator in function.decorator_list
    )


def _calls(function: ast.AST) -> set[str]:
    return {_name(node.func) for node in ast.walk(function) if isinstance(node, ast.Call)} - {None}


def _write_routes() -> dict[str, bool]:
    """Every write route as "file::handler", with whether it records."""
    found = {}
    for path in sorted(API_ROOT.rglob("*.py")):
        if "alembic" in path.parts:
            continue
        tree = ast.parse(path.read_text())
        functions = {node.name: node for node in ast.walk(tree) if isinstance(node, _FUNCTIONS)}
        calls = {name: _calls(node) for name, node in functions.items()}

        def records(name: str, seen: frozenset = frozenset()) -> bool:
            if "record_activity" in calls[name]:
                return True
            return any(
                records(called, seen | {name})
                for called in calls[name]
                if called in calls and called not in seen and called != name
            )

        for name, node in functions.items():
            if _is_write_route(node):
                found[f"{path.relative_to(API_ROOT).as_posix()}::{name}"] = records(name)
    return found


ROUTES = _write_routes()


def test_the_scan_finds_the_write_routes():
    assert len(ROUTES) > 100
    assert "routers/images.py::save_verification" in ROUTES


def test_every_write_route_records_or_is_listed():
    listed = NEVER_LOGGED.keys() | NOT_YET_LOGGED
    forgotten = sorted(route for route, records in ROUTES.items() if not records and route not in listed)
    assert forgotten == [], (
        "These write routes do not call record_activity. Record what they do, "
        "or list them in this file with the reason: " + ", ".join(forgotten)
    )


def test_a_route_that_records_is_not_listed():
    listed = NEVER_LOGGED.keys() | NOT_YET_LOGGED
    assert sorted(route for route, records in ROUTES.items() if records and route in listed) == []


def test_the_lists_name_only_routes_that_exist():
    assert sorted((NEVER_LOGGED.keys() | NOT_YET_LOGGED) - ROUTES.keys()) == []
    assert sorted(NEVER_LOGGED.keys() & NOT_YET_LOGGED) == []


# The words


def _text_keys(block: str) -> set[str]:
    """The keys of one `const NAME: Record<string, string> = {...}` block."""
    body = TEXTS.read_text().split(f"const {block}: Record<string, string> = {{", 1)[1].split("\n};", 1)[0]
    return set(re.findall(r"^\s+'?([a-z_.]+)'?: t\(", body, flags=re.MULTILINE))


def test_every_action_has_a_text_in_the_front_end():
    assert _text_keys("ACTION_TEXT") == set(ACTIONS)


def test_every_type_of_action_has_a_text_in_the_front_end():
    assert _text_keys("GROUP_TEXT") == set(GROUPS)
