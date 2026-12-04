"""
WildlifeNL: detection payloads and the API client.

Connect treats WildlifeNL as a notification channel for detections only.
When a detection rule fires, one detection is posted with the facts and
nothing else: no photo and no link, as agreed with WildlifeNL in November
2026. The photo stays here in Connect. Posted detections are never updated
or deleted.

The payload builder is pure so the coordinator and the tests produce the
same shape without a network.

WildlifeNL API (OpenAPI at {base}/openapi.yaml):
    POST {base}/auth/        {displayNameApp, email}  -> a login code is emailed
    PUT  {base}/auth/        {email, code}            -> {token, scopes, ...}
    POST {base}/detection/   DetectionRecord          -> Detection {ID, ...}
    GET  {base}/profile/me/                           -> the account's profile, with its roles
    GET  {base}/species/                              -> the species WildlifeNL knows
Header on the last three: Authorization: Bearer <token>. Posting a detection
needs the data-system role on the account, which the WildlifeNL team
grants, and a species name from their own list: any other name is answered
with a 404. Tokens do not expire. One detection holds one species, so a photo with two species is two
detections; Connect's alerts are per species already.
"""
from datetime import datetime
from typing import Any, Dict, List, Optional, Set
from zoneinfo import ZoneInfo

import httpx

from .timestamps import isoformat_with_offset

# Shown in the login email WildlifeNL sends.
APP_NAME = "AddaxAI Connect"
# The role an account needs before WildlifeNL accepts its detections.
REQUIRED_ROLE = "data-system"
# One sentence wherever an account turns out unable to send: at connect, at
# the connection check, and when a send is refused for the login (401) or
# the role (403).
CANNOT_SEND = (
    "This WildlifeNL account cannot send detections. Ask the WildlifeNL team "
    "for the data-system permission, then connect again."
)
REQUEST_TIMEOUT_SECONDS = 30


class WildlifeNLError(Exception):
    """A WildlifeNL API call failed. status is None for network errors."""

    def __init__(self, message: str, status: Optional[int] = None):
        super().__init__(message)
        self.status = status

    @property
    def is_permanent(self) -> bool:
        """A 4xx means the payload or the login is wrong; a retry cannot help."""
        return self.status is not None and 400 <= self.status < 500


def is_configured(config: Optional[Dict[str, Any]]) -> bool:
    config = config or {}
    return bool(config.get("email") and config.get("token"))


def build_detection(
    *,
    device_id: str,
    captured_at: datetime,
    tz: ZoneInfo,
    lat: Optional[float],
    lon: Optional[float],
    scientific_name: Optional[str],
    count: Optional[int],
    confidence: Optional[float],
    classifier: str,
) -> Dict[str, Any]:
    """One WildlifeNL detection for one detection alert.

    deploymentID is the camera, sensorType is visual, and the detection
    starts and ends at the capture time, since one photo is one moment.
    Every animal in the photo is one entry with the alert's confidence as a
    percentage, and a description that says it is an unchecked prediction
    of the project's model (classifier, its catalog name with the version).
    WildlifeNL shares its data openly, so whoever reads it should know no
    person looked at the photo, and which model the confidence belongs to.

    Raises ValueError when WildlifeNL cannot take it: without a location,
    without a scientific name (people, vehicles and labels for a group of
    taxa have none) or without a confidence. The caller skips the channel
    and logs why.
    """
    if lat is None or lon is None:
        raise ValueError("detection has no location")
    if not scientific_name:
        raise ValueError("label has no scientific name")
    if confidence is None:
        raise ValueError("detection has no confidence")
    moment = isoformat_with_offset(captured_at, tz)
    animal = {
        "confidence": round(confidence * 100),
        "description": prediction_note(classifier),
    }
    animals: List[Dict[str, Any]] = [dict(animal) for _ in range(max(count or 1, 1))]
    return {
        "speciesName": scientific_name,
        "deploymentID": device_id,
        "sensorType": "visual",
        "location": {"latitude": lat, "longitude": lon},
        "start": moment,
        "end": moment,
        "animals": animals,
    }


def prediction_note(classifier: str) -> str:
    """The description on every animal Connect sends."""
    return f"AI prediction by {classifier}, not checked by a person. Sent by {APP_NAME}."


class WildlifeNLClient:
    """The calls Connect makes, no retries. The queue drops a failed
    message like the other channels; the reason lands on the log row."""

    def __init__(self, base_url: str, token: Optional[str] = None):
        if not base_url:
            raise ValueError("WildlifeNL address is not set")
        self._base_url = base_url.rstrip("/")
        self._token = token

    def request_code(self, email: str) -> None:
        """Ask WildlifeNL to email a login code to this address."""
        self._request("POST", "/auth/", json={"displayNameApp": APP_NAME, "email": email})

    def authorize(self, email: str, code: str) -> Dict[str, Any]:
        """Trade the emailed code for a credential: token and scopes."""
        response = self._request("PUT", "/auth/", json={"email": email, "code": code})
        body = json_body(response)
        if not isinstance(body, dict) or not body.get("token"):
            raise unexpected(response)
        return body

    def create_detection(self, payload: Dict[str, Any]) -> str:
        response = self._request("POST", "/detection/", json=payload)
        body = json_body(response)
        if not isinstance(body, dict) or not body.get("ID"):
            raise unexpected(response)
        return str(body["ID"])

    def can_send(self) -> bool:
        """Whether the account holds the role that sends detections, read
        from its own profile. Asked at connect and by the connection check,
        so both mean the same thing. It proves the token still works too,
        and stores nothing at WildlifeNL."""
        response = self._request("GET", "/profile/me/")
        body = json_body(response)
        if not isinstance(body, dict):
            raise unexpected(response)
        return any(role.get("name") == REQUIRED_ROLE for role in body.get("roles") or [])

    def species_names(self) -> Set[str]:
        """The scientific names WildlifeNL knows. A detection with any
        other name is refused, so a rule may only name these."""
        response = self._request("GET", "/species/")
        body = json_body(response)
        if not isinstance(body, list):
            raise unexpected(response)
        return {species["name"] for species in body if isinstance(species, dict) and species.get("name")}

    def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        headers = {"Authorization": f"Bearer {self._token}"} if self._token else {}
        try:
            response = httpx.request(
                method, f"{self._base_url}{path}",
                headers=headers, timeout=REQUEST_TIMEOUT_SECONDS, **kwargs,
            )
        except httpx.HTTPError as e:
            raise WildlifeNLError(f"WildlifeNL request failed: {e}") from e
        if response.status_code >= 400:
            reason = error_detail(response)
            raise WildlifeNLError(
                f"WildlifeNL returned {response.status_code}" + (f": {reason}" if reason else ""),
                status=response.status_code,
            )
        return response


def unexpected(response: httpx.Response) -> WildlifeNLError:
    """A reply that is not what the API documents, such as a proxy's page
    instead of JSON. It carries the status, so callers treat it as a failure
    on WildlifeNL's side and not as a network error. The body is left out:
    it can be a whole HTML page."""
    return WildlifeNLError(
        f"WildlifeNL returned {response.status_code} with an answer Connect cannot read",
        status=response.status_code,
    )


def json_body(response: httpx.Response) -> Any:
    """The parsed body, or a WildlifeNLError when it is not JSON. A plain
    ValueError would slip past every caller: the worker would drop the
    detection without marking it failed."""
    try:
        return response.json()
    except ValueError as e:
        raise unexpected(response) from e


def error_detail(response: httpx.Response) -> str:
    """The reason in WildlifeNL's error body (RFC 9457 problem JSON, its
    "detail"). Empty for any other body, which can be a proxy's HTML page."""
    try:
        body = response.json()
    except ValueError:
        return ""
    if isinstance(body, dict) and body.get("detail"):
        return str(body["detail"])[:300]
    return ""
