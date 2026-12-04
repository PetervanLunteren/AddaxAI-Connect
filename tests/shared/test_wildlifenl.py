"""WildlifeNL detection payload and API client.

The builder is pure, the client is checked against a scripted httpx so the
exact calls (method, URL, header, body) are pinned without a network.
"""
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
import pytest

from shared import wildlifenl
from shared.wildlifenl import (
    WildlifeNLClient,
    WildlifeNLError,
    build_detection,
    is_configured,
)

AMSTERDAM = ZoneInfo("Europe/Amsterdam")
NOTE = "AI prediction by DeepFaune v1.4, not checked by a person. Sent by AddaxAI Connect."


def _facts(**overrides):
    facts = dict(
        device_id="861943071188840",
        captured_at=datetime(2026, 7, 1, 6, 30, 0),  # naive camera clock
        tz=AMSTERDAM,
        lat=52.44,
        lon=4.61,
        scientific_name="Capreolus capreolus",
        count=2,
        confidence=0.934,
        classifier="DeepFaune v1.4",
    )
    facts.update(overrides)
    return facts


class TestBuildDetection:
    def test_shape(self):
        assert build_detection(**_facts()) == {
            "speciesName": "Capreolus capreolus",
            "deploymentID": "861943071188840",
            "sensorType": "visual",
            "location": {"latitude": 52.44, "longitude": 4.61},
            "start": "2026-07-01T06:30:00+02:00",
            "end": "2026-07-01T06:30:00+02:00",
            "animals": [
                {"confidence": 93, "description": NOTE},
                {"confidence": 93, "description": NOTE},
            ],
        }

    def test_the_note_names_the_model_and_says_nobody_checked(self):
        assert NOTE == "AI prediction by DeepFaune v1.4, not checked by a person. Sent by AddaxAI Connect."

    def test_no_link_and_no_photo(self):
        assert "uri" not in build_detection(**_facts())

    def test_the_camera_clock_is_read_in_the_server_timezone(self):
        winter = build_detection(**_facts(captured_at=datetime(2026, 1, 15, 12, 0, 0)))
        assert winter["start"] == "2026-01-15T12:00:00+01:00"

    @pytest.mark.parametrize("count", [None, 0])
    def test_at_least_one_animal(self, count):
        assert len(build_detection(**_facts(count=count))["animals"]) == 1

    @pytest.mark.parametrize("field, reason", [
        ("lat", "location"),
        ("lon", "location"),
        ("scientific_name", "scientific name"),
        ("confidence", "confidence"),
    ])
    def test_refused_without(self, field, reason):
        with pytest.raises(ValueError, match=reason):
            build_detection(**_facts(**{field: None}))


class TestIsConfigured:
    def test_needs_email_and_token(self):
        assert is_configured({"email": "a@b.nl", "token": "t"}) is True
        assert is_configured({"email": "a@b.nl"}) is False
        assert is_configured({"token": "t"}) is False
        assert is_configured(None) is False


class FakeHttp:
    """Answers each request with the next scripted response and records it."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, method, url, headers=None, timeout=None, **kwargs):
        self.calls.append(dict(method=method, url=url, headers=headers, **kwargs))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def _json(status, body):
    return httpx.Response(status, json=body)


BASE = "https://test-api-wildlifenl.uu.nl/"


class TestClient:
    def test_request_code_sends_the_app_name_without_a_token(self, monkeypatch):
        http = FakeHttp(_json(200, "ok"))
        monkeypatch.setattr(httpx, "request", http)
        WildlifeNLClient(BASE).request_code("peter@example.org")
        call = http.calls[0]
        assert (call["method"], call["url"]) == ("POST", "https://test-api-wildlifenl.uu.nl/auth/")
        assert call["json"] == {"displayNameApp": "AddaxAI Connect", "email": "peter@example.org"}
        assert call["headers"] == {}

    def test_authorize_returns_the_credential(self, monkeypatch):
        credential = {"token": "tok", "scopes": ["data-system"], "email": "e", "userID": "u"}
        http = FakeHttp(_json(200, credential))
        monkeypatch.setattr(httpx, "request", http)
        assert WildlifeNLClient(BASE).authorize("e", "123456") == credential
        assert http.calls[0]["method"] == "PUT"
        assert http.calls[0]["json"] == {"email": "e", "code": "123456"}

    def test_authorize_without_a_token_is_an_error_with_the_status(self, monkeypatch):
        monkeypatch.setattr(httpx, "request", FakeHttp(_json(200, {"scopes": []})))
        with pytest.raises(WildlifeNLError, match="cannot read") as info:
            WildlifeNLClient(BASE).authorize("e", "1")
        # Not a network error (status None) and not a refusal (4xx)
        assert info.value.status == 200 and not info.value.is_permanent

    @pytest.mark.parametrize("call", [
        lambda c: c.create_detection({}),
        lambda c: c.authorize("e", "1"),
        lambda c: c.can_send(),
        lambda c: c.species_names(),
    ])
    def test_a_reply_that_is_not_json_is_a_wildlifenl_error(self, monkeypatch, call):
        # A proxy's page with status 200. A plain ValueError here would slip
        # past the worker, which would drop the detection without a trace.
        page = httpx.Response(200, text="<!DOCTYPE html><html>proxy</html>")
        monkeypatch.setattr(httpx, "request", FakeHttp(page))
        with pytest.raises(WildlifeNLError) as info:
            call(WildlifeNLClient(BASE, "tok"))
        assert info.value.status == 200
        assert "html" not in str(info.value).lower()

    def test_a_detection_reply_without_an_id_is_an_error(self, monkeypatch):
        monkeypatch.setattr(httpx, "request", FakeHttp(_json(200, {"error": "x"})))
        with pytest.raises(WildlifeNLError, match="cannot read"):
            WildlifeNLClient(BASE, "tok").create_detection({})

    def test_create_detection_posts_with_the_bearer_token(self, monkeypatch):
        http = FakeHttp(_json(200, {"ID": "det-1"}))
        monkeypatch.setattr(httpx, "request", http)
        payload = build_detection(**_facts())
        assert WildlifeNLClient(BASE, "tok").create_detection(payload) == "det-1"
        call = http.calls[0]
        assert call["url"] == "https://test-api-wildlifenl.uu.nl/detection/"
        assert call["headers"] == {"Authorization": "Bearer tok"}
        assert call["json"] == payload

    @pytest.mark.parametrize("roles, allowed", [
        ([{"ID": 2, "name": "data-system"}], True),
        ([{"ID": 5, "name": "nature-area-manager"}, {"ID": 2, "name": "data-system"}], True),
        ([{"ID": 5, "name": "nature-area-manager"}], False),
        ([], False),
        (None, False),
    ])
    def test_can_send_reads_the_role_from_the_profile(self, monkeypatch, roles, allowed):
        # Shapes as their test server answers, 4 Dec 2026
        http = FakeHttp(_json(200, {"ID": "u", "name": "Addax Data Science", "roles": roles}))
        monkeypatch.setattr(httpx, "request", http)
        assert WildlifeNLClient(BASE, "tok").can_send() is allowed
        assert (http.calls[0]["method"], http.calls[0]["url"]) == (
            "GET", "https://test-api-wildlifenl.uu.nl/profile/me/",
        )

    def test_species_names_are_the_scientific_names(self, monkeypatch):
        # WildlifeNL lists one name several times, once per breed
        listed = [
            {"ID": "1", "name": "Capreolus capreolus", "commonName": "Ree"},
            {"ID": "2", "name": "Bos taurus", "commonName": "Galloway"},
            {"ID": "3", "name": "Bos taurus", "commonName": "Hooglander"},
        ]
        http = FakeHttp(_json(200, listed))
        monkeypatch.setattr(httpx, "request", http)
        assert WildlifeNLClient(BASE, "tok").species_names() == {"Capreolus capreolus", "Bos taurus"}
        assert http.calls[0]["url"] == "https://test-api-wildlifenl.uu.nl/species/"

    def test_a_species_answer_that_is_no_list_is_an_error(self, monkeypatch):
        monkeypatch.setattr(httpx, "request", FakeHttp(_json(200, {"error": "x"})))
        with pytest.raises(WildlifeNLError, match="cannot read"):
            WildlifeNLClient(BASE, "tok").species_names()

    def test_a_4xx_is_permanent(self, monkeypatch):
        monkeypatch.setattr(httpx, "request", FakeHttp(_json(401, {"detail": "Missing bearer token."})))
        with pytest.raises(WildlifeNLError) as info:
            WildlifeNLClient(BASE, "tok").can_send()
        assert info.value.status == 401 and info.value.is_permanent
        assert "Missing bearer token" in str(info.value)

    def test_the_reason_comes_from_the_problem_json(self, monkeypatch):
        # Seen on their test server, 2 Dec 2026
        body = {"title": "Gateway Timeout", "status": 504,
                "detail": "could not send email because the SMTP server is unavailable, please try again"}
        monkeypatch.setattr(httpx, "request", FakeHttp(_json(504, body)))
        with pytest.raises(WildlifeNLError) as info:
            WildlifeNLClient(BASE).request_code("e@x.nl")
        assert str(info.value) == (
            "WildlifeNL returned 504: could not send email because the SMTP server is unavailable, please try again"
        )

    def test_an_error_page_shows_the_status_and_not_the_page(self, monkeypatch):
        page = httpx.Response(502, text="<!DOCTYPE html><html>Bad gateway</html>")
        monkeypatch.setattr(httpx, "request", FakeHttp(page))
        with pytest.raises(WildlifeNLError) as info:
            WildlifeNLClient(BASE, "tok").can_send()
        assert str(info.value) == "WildlifeNL returned 502"

    def test_a_5xx_is_not_permanent(self, monkeypatch):
        monkeypatch.setattr(httpx, "request", FakeHttp(_json(502, {})))
        with pytest.raises(WildlifeNLError) as info:
            WildlifeNLClient(BASE, "tok").can_send()
        assert not info.value.is_permanent

    def test_a_network_error_has_no_status(self, monkeypatch):
        monkeypatch.setattr(httpx, "request", FakeHttp(httpx.ConnectError("down")))
        with pytest.raises(WildlifeNLError) as info:
            WildlifeNLClient(BASE, "tok").can_send()
        assert info.value.status is None and not info.value.is_permanent

    def test_an_empty_address_is_refused(self):
        with pytest.raises(ValueError):
            WildlifeNLClient("")

    def test_the_role_name(self):
        assert wildlifenl.REQUIRED_ROLE == "data-system"
