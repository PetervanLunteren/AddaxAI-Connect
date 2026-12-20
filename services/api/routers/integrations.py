"""
Project integrations: EarthRanger (via Gundi), Sensing Clues (via Central)
and WildlifeNL.

One row per project and kind in project_integrations. The status, get
and delete endpoints are the same for every kind; configure and test are
per kind because what is stored and what a test does differ:

- EarthRanger stores the project's Gundi API key. The key is never
  returned; the page sees that a key is set, its last characters, and what
  the delivery worker recorded about the connection. The test posts a
  real event, because Gundi has no ping.
- Sensing Clues stores a Cluey account (username, password) and the group
  id it posts into; the address is a server setting
  (config.sensingclues_base_url), not per project. The password is never
  returned; the page sees the username and the group. Saving signs in
  first, so a wrong account is refused rather than stored. The group is
  picked from a list: the page logs in with the account and asks the
  groups endpoint below, which reads the groups that account belongs to,
  so nobody types a group number. That read leaves the
  account refused for about a second, which is why it happens while a
  person fills in a form and never on the delivery path; the note in
  shared/sensingclues.py has the measurements.
- WildlifeNL stores an account's email address and the token WildlifeNL
  gave it. Their login runs by a code they email: the page asks for a code
  for the address, the admin types the code in, and saving trades it for
  the token. The account needs the data-system role, which the WildlifeNL
  team grants; saving refuses an account without it. The address is a
  server setting (config.wildlifenl_base_url). The test only reads the
  account's profile, for that same role: a test detection would stay in
  their open data for good, and could raise an alarm for app users near
  the project. WildlifeNL takes a detection only for a species on its own
  list, so the species endpoint below says which of the project's labels
  it knows, for the rule dialog and the rule check alike.

Routes are mounted under /api/projects/{project_id}/integrations/{kind}
and are project admin only.
"""
import asyncio
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from shared.config import get_settings
from shared.database import get_async_session
from shared.earthranger import GundiClient, GundiError, build_test_event
from shared.models import DetectionAlertRule, Project, ProjectIntegration, User
from shared.project_channels import (
    EARTHRANGER,
    PROJECT_CHANNELS,
    SENSINGCLUES,
    WILDLIFENL,
    project_channel_of,
)
from shared import wildlifenl
from shared.sensingclues import (
    SensingCluesError,
    build_test_observation,
    client_from_config,
    is_configured,
    new_observation_id,
)
from auth.permissions import require_project_admin_access
from utils.activity import NO_CHANGES, changes, record_activity
from utils.taxonomy_lookup import named_labels


router = APIRouter(
    prefix="/api/projects/{project_id}/integrations",
    tags=["integrations"],
)


class IntegrationStatus(BaseModel):
    """What the integration page shows. One model for every kind; a
    vendor's own fields are simply null for the other kind. No credential
    is ever in here."""
    is_configured: bool
    is_enabled: bool = False
    api_key_hint: Optional[str] = None  # earthranger: last characters, to recognise the key
    group_id: Optional[int] = None  # sensingclues: the Cluey group
    group_name: Optional[str] = None  # sensingclues: that group's name, as Cluey gave it
    username: Optional[str] = None  # sensingclues, wildlifenl: the account that posts
    health_status: Optional[str] = None  # healthy | error | None (never tried)
    last_health_check: Optional[datetime] = None
    last_sent_at: Optional[datetime] = None
    last_error: Optional[str] = None
    events_sent: int = 0


class EarthRangerConfigRequest(BaseModel):
    api_key: str


class SensingCluesConfigRequest(BaseModel):
    username: str
    password: str
    group_id: int
    # Cluey's own name for the group, carried along from the list the page
    # showed so the settings page can name the group instead of numbering
    # it. Optional: a save made without the page still works.
    group_name: Optional[str] = None


class SensingCluesAccountRequest(BaseModel):
    """The account fields alone, before anything is saved. The groups
    endpoint takes these to sign in and read what that account can post
    into."""
    username: str
    password: str


class SensingCluesGroup(BaseModel):
    id: int
    name: str


class SensingCluesGroupsResponse(BaseModel):
    groups: list[SensingCluesGroup]


class WildlifeNLCodeRequest(BaseModel):
    email: str


class WildlifeNLConfigRequest(BaseModel):
    email: str
    code: str


class WildlifeNLSpeciesResponse(BaseModel):
    species: list[str]


class TestEventResponse(BaseModel):
    object_id: str


class TestObservationResponse(BaseModel):
    alert_id: str


# ---- shared by every kind ----

def known_kind(kind: str) -> str:
    """404 on a kind we do not have, like any other missing resource."""
    if kind not in PROJECT_CHANNELS:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown integration")
    return kind


def key_hint(api_key: Optional[str]) -> Optional[str]:
    """Enough of the key to tell two apart, never enough to use it."""
    if not api_key or len(api_key) < 8:
        return None
    return api_key[-4:]


def status_of(kind: str, integration: Optional[ProjectIntegration]) -> IntegrationStatus:
    config: Dict[str, Any] = (integration.config or {}) if integration is not None else {}
    recorded: Dict[str, Any] = {}
    if integration is not None:
        recorded = dict(
            is_enabled=integration.is_enabled,
            health_status=integration.health_status,
            last_health_check=integration.last_health_check,
            last_sent_at=integration.last_sent_at,
            last_error=integration.last_error,
            events_sent=integration.events_sent or 0,
        )
    if kind == EARTHRANGER:
        return IntegrationStatus(
            is_configured=bool(config.get("api_key")),
            api_key_hint=key_hint(config.get("api_key")),
            **recorded,
        )
    if kind == SENSINGCLUES:
        return IntegrationStatus(
            is_configured=is_configured(config),
            group_id=config.get("group_id"),
            group_name=config.get("group_name"),
            username=config.get("username"),
            **recorded,
        )
    if kind == WILDLIFENL:
        return IntegrationStatus(
            is_configured=wildlifenl.is_configured(config),
            username=config.get("email"),
            **recorded,
        )
    raise KeyError(kind)


async def load_integration(db: AsyncSession, kind: str, project_id: int) -> Optional[ProjectIntegration]:
    return (await db.execute(
        select(ProjectIntegration).where(
            ProjectIntegration.project_id == project_id,
            ProjectIntegration.kind == kind,
        )
    )).scalar_one_or_none()


async def save_config(
    db: AsyncSession, user: User, kind: str, project_id: int, config: Dict[str, Any]
) -> ProjectIntegration:
    """Upsert the row, enable it, and reset the recorded health: the next
    event or test tells whether the new setting works."""
    integration = await load_integration(db, kind, project_id)
    if integration is None:
        integration = ProjectIntegration(project_id=project_id, kind=kind, config={})
        db.add(integration)
    # Every save is a line, also one with the same setting: it reconnects.
    differs = changes({"config": integration.config}, {"config": config})
    await record_activity(
        db, user, "integration.configure", project_id=project_id, target=kind,
        details=differs if differs != NO_CHANGES else None,
    )
    integration.config = config
    integration.is_enabled = True
    integration.health_status = None
    integration.last_health_check = None
    integration.last_error = None
    await db.commit()
    await db.refresh(integration)
    return integration


async def record_health(db: AsyncSession, integration: ProjectIntegration, error: Optional[str]) -> None:
    """Stamp a test's outcome on the row. error None means healthy."""
    integration.health_status = "error" if error else "healthy"
    integration.last_health_check = datetime.now(timezone.utc)
    integration.last_error = error[:1000] if error else None
    await db.commit()


async def test_location(db: AsyncSession, project_id: int) -> Tuple[Optional[float], Optional[float]]:
    """Somewhere on the project's map for a test: the project area's
    centre, else the first site. (None, None) when the project has neither."""
    row = (await db.execute(
        text("""
            SELECT ST_Y(ST_Centroid(location::geometry)) AS lat,
                   ST_X(ST_Centroid(location::geometry)) AS lon
            FROM projects WHERE id = :project_id AND location IS NOT NULL
        """),
        {"project_id": project_id},
    )).first()
    if row is None:
        row = (await db.execute(
            text("""
                SELECT ST_Y(location::geometry) AS lat, ST_X(location::geometry) AS lon
                FROM sites WHERE project_id = :project_id ORDER BY id LIMIT 1
            """),
            {"project_id": project_id},
        )).first()
    if row is None:
        return None, None
    return row.lat, row.lon


async def require_test_location(db: AsyncSession, project_id: int, what: str) -> Tuple[float, float]:
    lat, lon = await test_location(db, project_id)
    if lat is None or lon is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Add a site or a project area first, the test {what} needs a location",
        )
    return lat, lon


@router.get("/{kind}", response_model=IntegrationStatus)
async def get_integration(
    project_id: int,
    kind: str,
    user: User = Depends(require_project_admin_access),
    db: AsyncSession = Depends(get_async_session),
):
    known_kind(kind)
    return status_of(kind, await load_integration(db, kind, project_id))


@router.delete("/{kind}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_integration(
    project_id: int,
    kind: str,
    user: User = Depends(require_project_admin_access),
    db: AsyncSession = Depends(get_async_session),
):
    """Forget the setting. Rules on the channel stay as they are and simply
    stop delivering until it is saved again."""
    known_kind(kind)
    integration = await load_integration(db, kind, project_id)
    if integration is not None:
        await db.delete(integration)
        await record_activity(db, user, "integration.remove", project_id=project_id, target=kind)
        await db.commit()


# ---- EarthRanger ----

@router.put("/earthranger", response_model=IntegrationStatus)
async def configure_earthranger(
    project_id: int,
    request: EarthRangerConfigRequest,
    user: User = Depends(require_project_admin_access),
    db: AsyncSession = Depends(get_async_session),
):
    """Save the Gundi API key and enable the integration."""
    api_key = request.api_key.strip()
    if len(api_key) < 8:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="API key looks too short",
        )
    # A paste that grabbed surrounding text fails only at the first send,
    # with Gundi's cryptic "anonymous is not a valid UUID". Catch it here.
    if any(ch.isspace() for ch in api_key):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="API key contains spaces, copy it with the copy button in the Gundi portal",
        )
    integration = await save_config(db, user, EARTHRANGER, project_id, {"api_key": api_key})
    return status_of(EARTHRANGER, integration)


@router.post("/earthranger/test", response_model=TestEventResponse)
async def send_test_event(
    project_id: int,
    user: User = Depends(require_project_admin_access),
    db: AsyncSession = Depends(get_async_session),
):
    """Post one real test event through Gundi and record the outcome as the
    connection's health. 400 with Gundi's reason when it fails."""
    integration = await load_integration(db, EARTHRANGER, project_id)
    api_key = (integration.config or {}).get("api_key") if integration else None
    if not integration or not api_key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="EarthRanger is not set up for this project",
        )
    lat, lon = await require_test_location(db, project_id, "event")
    project = await db.get(Project, project_id)
    event = build_test_event(project_name=project.name, lat=lat, lon=lon)
    client = GundiClient(api_key)
    try:
        # httpx sync client off the event loop, like the statistics fits
        object_id = await asyncio.to_thread(client.create_event, event)
    except GundiError as e:
        await record_health(db, integration, str(e))
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    await record_health(db, integration, None)
    return TestEventResponse(object_id=object_id)


# ---- Sensing Clues ----

SENSINGCLUES_NOT_SET_UP = "Sensing Clues is not set up for this project"


def validate_group_id(group_id: int) -> None:
    """An explicit 400 with a readable detail, like the API key checks,
    rather than a pydantic 422 the page cannot show."""
    if group_id <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The group id is a positive whole number",
        )


def user_detail(error: SensingCluesError) -> str:
    """What the page shows for a failed call. Cluey answers the cases a
    user can actually fix with a bare status and its own wording, which
    tells them nothing, so those get a sentence. Anything else keeps its
    own message, shortened, because a wrong address can answer with a
    whole web page."""
    if error.status == 401:
        return "Could not sign in to Sensing Clues. Check the username and the password."
    if error.status == 404:
        return ("Sensing Clues refused the group. Check that the group id is right and that the "
                "account is a member of it.")
    if error.status is not None:
        return (f"Sensing Clues answered {error.status}. Try again, and if it keeps happening "
                "ask your server admin to check the Sensing Clues address.")
    return str(error)


def account_from_request(username: str, password: str) -> Dict[str, Any]:
    """The account fields as the client wants them. The password is stored
    and sent as typed: trimming it would silently break a password that
    really ends in a space. The address is a server setting."""
    return {
        "username": username.strip(),
        "password": password,
    }


def client_or_400(config: Dict[str, Any]):
    try:
        return client_from_config(config, get_settings().sensingclues_base_url)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Fill in the username and the password",
        )


@router.post("/sensingclues/groups", response_model=SensingCluesGroupsResponse)
async def list_sensingclues_groups(
    project_id: int,
    request: SensingCluesAccountRequest,
    user: User = Depends(require_project_admin_access),
    db: AsyncSession = Depends(get_async_session),
):
    """The groups an account can post into, for the setup screen's
    dropdown.

    Nothing is stored: the page calls this while someone is still filling
    the form, so the account arrives in the body rather than from a saved
    row. Signing in proves the account and the list proves the
    membership, which together is everything a save needs to be sure of.

    A project admin can read the groups of any account whose password
    they know, which is the account they are about to connect anyway.
    """
    config = account_from_request(request.username, request.password)
    client = client_or_400(config)
    try:
        # httpx sync client off the event loop, like the statistics fits
        groups = await asyncio.to_thread(client.list_groups)
    except SensingCluesError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=user_detail(e))
    return SensingCluesGroupsResponse(
        groups=[
            SensingCluesGroup(id=int(g["id"]), name=g["name"])
            for g in groups
            if g["id"].isdigit()
        ]
    )


@router.put("/sensingclues", response_model=IntegrationStatus)
async def configure_sensingclues(
    project_id: int,
    request: SensingCluesConfigRequest,
    user: User = Depends(require_project_admin_access),
    db: AsyncSession = Depends(get_async_session),
):
    """Save the Cluey account and the group it posts into.

    The account is checked before anything is stored, by signing in with
    it. The group is not checked again here. The page picked it from the
    list this account answered a moment ago, so the membership is already
    proven, and reading the list once more would leave the account
    refused for the next second, exactly when someone presses the test
    button. A save made outside the page, with a group the account cannot
    reach, is caught by the test observation instead.
    """
    validate_group_id(request.group_id)
    config = {
        **account_from_request(request.username, request.password),
        "group_id": request.group_id,
    }
    if request.group_name:
        config["group_name"] = request.group_name.strip()
    client = client_or_400(config)
    try:
        # httpx sync client off the event loop, like the statistics fits.
        # ensure_token, not login: a save lands right after the page read
        # the group list, which leaves the account refused for a moment.
        await asyncio.to_thread(client.ensure_token)
    except SensingCluesError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=user_detail(e))

    integration = await save_config(db, user, SENSINGCLUES, project_id, config)
    await ensure_default_sensingclues_rule(db, project_id, user.id)
    return status_of(SENSINGCLUES, integration)


async def ensure_default_sensingclues_rule(
    db: AsyncSession, project_id: int, user_id: int
) -> None:
    """Give a newly connected project one detection rule that posts every
    label above threshold to Sensing Clues, so connecting is enough and no
    admin has to build a rule by hand. Only when the project has no Sensing
    Clues detection rule yet, so a cleared default stays cleared unless the
    project reconnects fresh. Camera and theft watch stay empty, which is
    already their "off". The cooldown is the project's independence interval
    (30 when disabled), matching the rule editor's default, so one visit
    gives one observation.
    """
    rows = (await db.execute(
        select(DetectionAlertRule).where(DetectionAlertRule.project_id == project_id)
    )).scalars().all()
    if any(project_channel_of(r.channels) == SENSINGCLUES for r in rows):
        return
    project = await db.get(Project, project_id)
    db.add(DetectionAlertRule(
        project_id=project_id,
        created_by_user_id=user_id,
        species=None,  # all labels
        site_ids=None,  # all sites
        channels=[SENSINGCLUES],
        cooldown_minutes=(project.independence_interval_minutes or 30),
        cooldown_state={},
    ))
    await db.commit()


@router.post("/sensingclues/test", response_model=TestObservationResponse)
async def send_test_observation(
    project_id: int,
    user: User = Depends(require_project_admin_access),
    db: AsyncSession = Depends(get_async_session),
):
    """Post one real test observation into the group and record the
    outcome as the connection's health. 400 with Cluey's reason when it
    fails."""
    integration = await load_integration(db, SENSINGCLUES, project_id)
    config = (integration.config or {}) if integration else {}
    if not integration or not is_configured(config):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=SENSINGCLUES_NOT_SET_UP,
        )
    lat, lon = await require_test_location(db, project_id, "observation")
    project = await db.get(Project, project_id)
    observation = build_test_observation(
        observation_id=new_observation_id(), project_name=project.name, lat=lat, lon=lon,
    )
    # A fresh client per test: one login per click, no token kept in the API
    client = client_or_400(config)
    try:
        alert_id = await asyncio.to_thread(
            client.create_observation, config["group_id"], observation
        )
    except SensingCluesError as e:
        await record_health(db, integration, str(e))
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=user_detail(e))
    await record_health(db, integration, None)
    return TestObservationResponse(alert_id=alert_id)


# ---- WildlifeNL ----

WILDLIFENL_NOT_SET_UP = "WildlifeNL is not set up for this project"


def wildlifenl_client(token: Optional[str] = None) -> wildlifenl.WildlifeNLClient:
    return wildlifenl.WildlifeNLClient(get_settings().wildlifenl_base_url, token)


def wildlifenl_detail(error: wildlifenl.WildlifeNLError, refused: str) -> str:
    """What the page shows for a failed call, always ending with what
    WildlifeNL or the network said: the step's own sentence first when
    WildlifeNL refused it (any 4xx, so no list of codes to keep), a plain
    lead when it failed on its side or could not be reached."""
    if error.is_permanent:
        return f"{refused} {error}"
    if error.status is not None:
        return f"WildlifeNL could not handle this right now. {error}"
    return f"Could not reach WildlifeNL. {error}"


async def require_can_send(token: str) -> None:
    """400 unless the account behind the token may send detections. The one
    test for connecting and for the connection check."""
    try:
        allowed = await asyncio.to_thread(wildlifenl_client(token).can_send)
    except wildlifenl.WildlifeNLError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=wildlifenl_detail(e, wildlifenl.CANNOT_SEND),
        )
    if not allowed:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=wildlifenl.CANNOT_SEND)


def clean_email(email: str) -> str:
    email = email.strip()
    if "@" not in email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Fill in an email address",
        )
    return email


@router.post("/wildlifenl/code", status_code=status.HTTP_204_NO_CONTENT)
async def request_wildlifenl_code(
    project_id: int,
    request: WildlifeNLCodeRequest,
    user: User = Depends(require_project_admin_access),
    db: AsyncSession = Depends(get_async_session),
):
    """Ask WildlifeNL to email a login code to the address. Nothing is
    stored; the code comes back with the save below."""
    try:
        await asyncio.to_thread(wildlifenl_client().request_code, clean_email(request.email))
    except wildlifenl.WildlifeNLError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=wildlifenl_detail(e, "WildlifeNL refused this email address. Check it and try again."),
        )


@router.put("/wildlifenl", response_model=IntegrationStatus)
async def configure_wildlifenl(
    project_id: int,
    request: WildlifeNLConfigRequest,
    user: User = Depends(require_project_admin_access),
    db: AsyncSession = Depends(get_async_session),
):
    """Trade the emailed code for a token and save it. Refused when the
    account lacks the data-system role, so a connection that cannot send
    is never stored. Seeds no rule: what goes to an open data platform is
    picked on purpose."""
    email = clean_email(request.email)
    try:
        credential = await asyncio.to_thread(
            wildlifenl_client().authorize, email, request.code.strip(),
        )
    except wildlifenl.WildlifeNLError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=wildlifenl_detail(e, "WildlifeNL did not accept this code. Check it, or send a new one."),
        )
    await require_can_send(credential["token"])
    integration = await save_config(
        db, user, WILDLIFENL, project_id, {"email": email, "token": credential["token"]},
    )
    return status_of(WILDLIFENL, integration)


@router.post("/wildlifenl/test", status_code=status.HTTP_204_NO_CONTENT)
async def check_wildlifenl(
    project_id: int,
    user: User = Depends(require_project_admin_access),
    db: AsyncSession = Depends(get_async_session),
):
    """Check that WildlifeNL still accepts the saved login and that the
    account may still send, by reading its profile, and record the outcome
    as the connection's health. Posts nothing."""
    integration = await load_integration(db, WILDLIFENL, project_id)
    config = (integration.config or {}) if integration else {}
    if not integration or not wildlifenl.is_configured(config):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=WILDLIFENL_NOT_SET_UP)
    try:
        await require_can_send(config["token"])
    except HTTPException as e:
        await record_health(db, integration, e.detail)
        raise
    await record_health(db, integration, None)


async def wildlifenl_labels(db: AsyncSession, project_id: int) -> list[str]:
    """The project's labels WildlifeNL can take: those whose scientific name
    is on WildlifeNL's own species list. Read from WildlifeNL each time, so
    there is no copy to go stale; it is asked when an admin opens the rule
    dialog or saves a rule, never on the delivery path. The one answer for
    the dialog (what to offer) and the rule check (what to accept)."""
    integration = await load_integration(db, WILDLIFENL, project_id)
    config = (integration.config or {}) if integration else {}
    if not integration or not wildlifenl.is_configured(config):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=WILDLIFENL_NOT_SET_UP)
    try:
        known = await asyncio.to_thread(wildlifenl_client(config["token"]).species_names)
    except wildlifenl.WildlifeNLError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=wildlifenl_detail(e, wildlifenl.CANNOT_SEND),
        )
    project = await db.get(Project, project_id)
    return sorted(
        label for label, name in (await named_labels(db, project)).items() if name in known
    )


@router.get("/wildlifenl/species", response_model=WildlifeNLSpeciesResponse)
async def list_wildlifenl_species(
    project_id: int,
    user: User = Depends(require_project_admin_access),
    db: AsyncSession = Depends(get_async_session),
):
    """The labels a WildlifeNL rule of this project may name."""
    return WildlifeNLSpeciesResponse(species=await wildlifenl_labels(db, project_id))
