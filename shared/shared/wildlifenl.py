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
    GET  {base}/profile/me/                           -> the account's profile
Header on the last two: Authorization: Bearer <token>. Posting a detection
needs the data-system scope on the account, which the WildlifeNL team
grants. One detection holds one species, so a photo with two species is two
detections; Connect's alerts are per species already.
"""
from datetime import datetime
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

import httpx

from .timestamps import isoformat_with_offset

# Shown in the login email WildlifeNL sends.
APP_NAME = "AddaxAI Connect"
# The scope an account needs before WildlifeNL accepts its detections.
REQUIRED_SCOPE = "data-system"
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
) -> Dict[str, Any]:
    """One WildlifeNL detection for one detection alert.

    deploymentID is the camera, sensorType is visual, and the detection
    starts and ends at the capture time, since one photo is one moment.
    Every animal in the photo is one entry with the alert's confidence as a
    percentage.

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
    animal = {"confidence": round(confidence * 100)}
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


class WildlifeNLClient:
    """The four calls Connect makes, no retries. The queue drops a failed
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
        body = self._request("PUT", "/auth/", json={"email": email, "code": code}).json()
        if not isinstance(body, dict) or not body.get("token"):
            raise WildlifeNLError(f"Unexpected WildlifeNL login response: {body!r}")
        return body

    def create_detection(self, payload: Dict[str, Any]) -> str:
        body = self._request("POST", "/detection/", json=payload).json()
        if not isinstance(body, dict) or not body.get("ID"):
            raise WildlifeNLError(f"Unexpected WildlifeNL response: {body!r}")
        return str(body["ID"])

    def profile(self) -> Dict[str, Any]:
        """The account's own profile. Read by the connection check: it
        proves the token still works and stores nothing at WildlifeNL."""
        return self._request("GET", "/profile/me/").json()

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
            raise WildlifeNLError(
                f"WildlifeNL returned {response.status_code}: {error_detail(response)}",
                status=response.status_code,
            )
        return response


def error_detail(response: httpx.Response) -> str:
    """The reason in WildlifeNL's error body (RFC 9457 problem JSON, its
    "detail"), else the start of the raw body."""
    try:
        body = response.json()
    except ValueError:
        body = None
    if isinstance(body, dict) and body.get("detail"):
        return str(body["detail"])[:300]
    return response.text[:300]
