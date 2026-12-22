"""
The receiver against sparrow-comm's real device API, sending what a SPARROW
unit sends (rest_client.py in microsoft/SPARROW): a multipart form with the
photo, auth_key, unique_id and a metadata JSON.
"""
import json

import pytest
from fastapi.testclient import TestClient
from sparrow_comm.store import Store

from main import create_app, model_settings_from_env

UNIT_ID = "e75215ba05d9"
EMAIL = "admin@example.org"
PHOTO_NAME = "9527000OM7L01FUM_00_20261222134859.jpg"
PHOTO = b"\xff\xd8\xff\xe0 not a real jpeg, the receiver never opens it"
SETTINGS = {
    "model_keep_blanks": True,
    "model_detection_threshold": 1.01,
    "model_classification_enabled": False,
}


@pytest.fixture
def setup(tmp_path):
    """An app, its upload folder, and the API key of one onboarded unit."""
    upload_dir = tmp_path / "uploads"
    db_path = tmp_path / "state" / "sparrow-comm.db"
    client = TestClient(create_app(upload_dir, db_path, SETTINGS))
    # In production `sparrow-comm keys issue` writes the key to the same file.
    key = Store(db_path, tmp_path).issue_onboarding_key(project_id=1, email=EMAIL)
    response = client.post(
        "/v1/onboarding",
        json={"unit_id": UNIT_ID},
        headers={"X-API-Key": key, "X-Email": EMAIL},
    )
    assert response.status_code == 200, response.text
    return client, upload_dir, key


def upload(client, key, name=PHOTO_NAME, detections=()):
    return client.post(
        "/v1/uploads/image",
        files={"file": (name, PHOTO, "image/jpeg")},
        data={
            "auth_key": key,
            "unique_id": UNIT_ID,
            "metadata": json.dumps({
                "image_name": name,
                "captured_at": "2026-12-22T13:48:59Z",
                "detections": list(detections),
            }),
        },
    )


def test_photo_lands_in_the_sparrow_folder_unchanged(setup):
    client, upload_dir, key = setup
    response = upload(client, key)
    assert response.status_code == 201, response.text
    assert (upload_dir / "SPARROW" / PHOTO_NAME).read_bytes() == PHOTO
    # No hidden temp file is left behind for ingestion to trip over.
    assert [p.name for p in (upload_dir / "SPARROW").iterdir()] == [PHOTO_NAME]


def test_same_photo_twice_is_one_file(setup):
    client, upload_dir, key = setup
    assert upload(client, key).status_code == 201
    assert upload(client, key).status_code == 201
    assert [p.name for p in (upload_dir / "SPARROW").iterdir()] == [PHOTO_NAME]


def test_wrong_key_is_refused(setup):
    client, upload_dir, _ = setup
    assert upload(client, "not-the-key").status_code == 401
    assert not (upload_dir / "SPARROW").exists()


def test_photo_with_a_person_is_dropped_by_sparrow_comm(setup):
    # Not our choice: sparrow-comm drops these before the sink. It matters
    # only when the unit detects (threshold below 1). See DEVELOPERS.md.
    client, upload_dir, key = setup
    response = upload(client, key, detections=[{"label": "person", "confidence": 0.9}])
    assert response.json()["discarded"] is True
    assert not (upload_dir / "SPARROW").exists()


def test_audio_is_refused(setup):
    client, _, key = setup
    response = client.post(
        "/v1/audio_uploads",
        files={"file": ("clip.wav", b"RIFF", "audio/wav")},
        data={"auth_key": key, "unique_id": UNIT_ID, "metadata": "{}"},
    )
    assert response.status_code == 400


def test_model_settings_are_the_servers(setup):
    # The unit asks this every minute, with a JSON body (inference.py).
    client, _, key = setup
    response = client.post("/v1/model_settings", json={"auth_key": key, "unique_id": UNIT_ID})
    assert response.status_code == 200
    body = response.json()
    assert body["keep_blanks"] is True
    assert body["detection_threshold"] == 1.01
    assert body["classification_enabled"] is False


def test_metrics_are_accepted_and_not_stored(setup):
    client, _, key = setup
    response = client.post(
        "/v1/system_metrics",
        json={"auth_key": key, "unique_id": UNIT_ID, "cpu_temp_c": 51.0},
    )
    assert response.status_code == 200


def test_settings_from_env(monkeypatch):
    monkeypatch.setenv("SPARROW_KEEP_BLANKS", "True")
    monkeypatch.setenv("SPARROW_DETECTION_THRESHOLD", "0.4")
    monkeypatch.setenv("SPARROW_CLASSIFICATION_ENABLED", "false")
    assert model_settings_from_env() == {
        "model_keep_blanks": True,
        "model_detection_threshold": 0.4,
        "model_classification_enabled": False,
    }


def test_a_typo_in_a_setting_stops_the_service(monkeypatch):
    monkeypatch.setenv("SPARROW_KEEP_BLANKS", "yes")
    monkeypatch.setenv("SPARROW_DETECTION_THRESHOLD", "0.4")
    monkeypatch.setenv("SPARROW_CLASSIFICATION_ENABLED", "false")
    with pytest.raises(ValueError, match="SPARROW_KEEP_BLANKS"):
        model_settings_from_env()
