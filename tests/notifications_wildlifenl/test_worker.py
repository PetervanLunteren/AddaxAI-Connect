"""The WildlifeNL worker: one message in, one detection out, outcome recorded.

WildlifeNL and the database are stubbed at the worker's own seams, so these
tests exercise the shipped code path: the missing login, the post, and what
lands on the log and integration rows for each outcome.
"""
from types import SimpleNamespace

import pytest

import worker
from shared.wildlifenl import WildlifeNLError


class FakeClient:
    instances = []
    fail = None  # set on the class to make the next post fail

    def __init__(self, base_url, token):
        self.base_url = base_url
        self.token = token
        self.detections = []
        FakeClient.instances.append(self)

    def create_detection(self, payload):
        if self.fail:
            raise self.fail
        self.detections.append(payload)
        return "det-1"


@pytest.fixture
def spies(monkeypatch):
    """Stub every boundary and hand back what was recorded."""
    FakeClient.instances = []
    FakeClient.fail = None
    rec = SimpleNamespace(
        statuses=[], successes=[], failures=[],
        config={"email": "peter@example.org", "token": "tok"},
    )
    monkeypatch.setattr(worker, "WildlifeNLClient", FakeClient)
    monkeypatch.setattr(worker, "load_config", lambda pid: rec.config)
    monkeypatch.setattr(worker, "record_success", lambda pid: rec.successes.append(pid))
    monkeypatch.setattr(worker, "record_failure", lambda pid, err: rec.failures.append((pid, err)))
    monkeypatch.setattr(
        worker, "update_notification_status",
        lambda log_id, status, error_message=None: rec.statuses.append((log_id, status, error_message)),
    )
    return rec


def _message(**overrides):
    message = {
        "notification_log_id": 11,
        "project_id": 3,
        "event": {"speciesName": "Capreolus capreolus"},
        "attachment_minio_path": "annotated/abc.jpg",
    }
    message.update(overrides)
    return message


def test_a_detection_is_posted_with_the_saved_token(spies):
    worker.process_message(_message())
    client = FakeClient.instances[0]
    assert client.token == "tok"
    assert client.detections == [{"speciesName": "Capreolus capreolus"}]
    assert spies.statuses == [(11, "sent", None)]
    assert spies.successes == [3]
    assert spies.failures == []


def test_a_failed_post_marks_the_log_and_the_integration(spies):
    FakeClient.fail = WildlifeNLError("WildlifeNL returned 422: unknown species", status=422)
    worker.process_message(_message())
    reason = "WildlifeNL returned 422: unknown species"
    assert spies.statuses == [(11, "failed", reason)]
    assert spies.failures == [(3, reason)]
    assert spies.successes == []


@pytest.mark.parametrize("status", [401, 403])
def test_a_refused_login_or_a_missing_role_says_how_to_fix_it(spies, status):
    # 403 seen on 4 Dec 2026, after the role was taken off the account
    FakeClient.fail = WildlifeNLError(f"WildlifeNL returned {status}: not authorized", status=status)
    worker.process_message(_message())
    assert spies.failures == [(3, worker.CANNOT_SEND)]
    assert "data-system" in worker.CANNOT_SEND and "connect again" in worker.CANNOT_SEND


@pytest.mark.parametrize("config", [None, {}, {"email": "peter@example.org"}])
def test_no_login_fails_without_posting(spies, config):
    spies.config = config
    worker.process_message(_message())
    assert FakeClient.instances == []
    assert spies.statuses == [(11, "failed", worker.NOT_SET_UP)]


@pytest.mark.parametrize("broken", [
    {"notification_log_id": None},
    {"project_id": None},
    {"event": "not a dict"},
])
def test_an_invalid_message_is_dropped(spies, broken):
    worker.process_message(_message(**broken))
    assert FakeClient.instances == []
    assert spies.statuses == []


def test_an_unreadable_answer_is_recorded_as_failed(spies, monkeypatch):
    """The real client against a proxy's page with status 200. Before the
    client raised its own error here, the plain ValueError slipped past this
    worker and the log row stayed pending for good."""
    import httpx
    from shared.wildlifenl import WildlifeNLClient

    monkeypatch.setattr(worker, "WildlifeNLClient", WildlifeNLClient)
    monkeypatch.setattr(
        httpx, "request",
        lambda *args, **kwargs: httpx.Response(200, text="<!DOCTYPE html><html>proxy</html>"),
    )
    worker.process_message(_message())
    reason = "WildlifeNL returned 200 with an answer Connect cannot read"
    assert spies.statuses == [(11, "failed", reason)]
    assert spies.failures == [(3, reason)]
    assert spies.successes == []
