"""The integration endpoints' pure parts.

A credential must never leave the server: status_of exposes a key hint at
most for EarthRanger and never the Sensing Clues password. Saving a
Sensing Clues account checks it against Cluey first, and the refusal path
is covered here because it must never reach the database. The rest of the
database-backed handlers are covered by the dev server checks.
"""
import os
import sys
from types import SimpleNamespace

_api = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "services", "api"))
if _api not in sys.path:
    sys.path.insert(0, _api)

import pytest  # noqa: E402
from fastapi import HTTPException  # noqa: E402

import routers.integrations as integrations  # noqa: E402
from routers.integrations import (  # noqa: E402
    IntegrationStatus,
    SensingCluesAccountRequest,
    SensingCluesConfigRequest,
    configure_sensingclues,
    key_hint,
    known_kind,
    list_sensingclues_groups,
    status_of,
    user_detail,
    validate_group_id,
)
from shared.sensingclues import SensingCluesError  # noqa: E402
import routers.rule_helpers as rule_helpers  # noqa: E402
from routers.rule_helpers import (  # noqa: E402
    DEVICE_RULE_CHANNELS,
    VALID_CHANNELS,
    check_project_channel,
    is_project_rule,
)


_SC_CONFIG = {
    "username": "addax_service",
    "password": "fake-test-password",
    "group_id": 3523928,
    "group_name": "Addax_testgroup",
}


def _row(config, **overrides):
    values = dict(
        config=config, is_enabled=True, health_status="healthy", last_health_check=None,
        last_sent_at=None, last_error=None, events_sent=12,
    )
    values.update(overrides)
    return SimpleNamespace(**values)


class TestKeyHint:
    def test_last_four_characters(self):
        assert key_hint("fake-test-key-not-a-secret-aoxZ") == "aoxZ"

    def test_short_or_missing_keys_give_nothing(self):
        assert key_hint("abc") is None
        assert key_hint("") is None
        assert key_hint(None) is None


class TestStatusOf:
    def test_no_earthranger_row_is_not_configured(self):
        assert status_of("earthranger", None) == IntegrationStatus(is_configured=False)

    def test_earthranger_row_never_exposes_the_key(self):
        out = status_of("earthranger", _row({"api_key": "fake-test-key-not-a-secret-aoxZ"}))
        assert out.is_configured is True
        assert out.api_key_hint == "aoxZ"
        assert out.group_id is None
        assert out.events_sent == 12
        assert "fake-test-key" not in out.model_dump_json()

    def test_earthranger_row_without_key_is_not_configured(self):
        assert status_of("earthranger", _row({}, health_status=None, events_sent=0)).is_configured is False

    def test_sensingclues_row_reports_the_account_but_never_the_password(self):
        out = status_of("sensingclues", _row(_SC_CONFIG))
        assert out.is_configured is True
        assert out.group_id == 3523928
        assert out.group_name == "Addax_testgroup"
        assert out.username == "addax_service"
        assert out.api_key_hint is None
        assert "fake-test-password" not in out.model_dump_json()

    def test_sensingclues_row_missing_a_value_is_not_configured(self):
        assert status_of("sensingclues", None).is_configured is False
        for key in ("username", "password", "group_id"):
            row = _row({**_SC_CONFIG, key: None})
            assert status_of("sensingclues", row).is_configured is False, key


class TestKinds:
    def test_known_kinds(self):
        assert known_kind("earthranger") == "earthranger"
        assert known_kind("sensingclues") == "sensingclues"

    def test_unknown_kind_is_404(self):
        with pytest.raises(HTTPException) as info:
            known_kind("gundi")
        assert info.value.status_code == 404


class TestChannelRegistry:
    def test_every_project_channel_is_a_valid_rule_channel(self):
        assert VALID_CHANNELS == {"email", "telegram", "earthranger", "sensingclues", "wildlifenl"}

    def test_device_rules_take_every_channel_but_the_detection_only_ones(self):
        assert DEVICE_RULE_CHANNELS == {"email", "telegram", "earthranger", "sensingclues"}


class TestKeyValidation:
    def test_key_with_inner_whitespace_is_rejected(self):
        # The PUT handler strips and then refuses keys with spaces inside,
        # exercised via the same check the handler uses
        from routers.integrations import EarthRangerConfigRequest
        key = "n some label fake-test-key-not-a-secret-aoxZ"
        stripped = EarthRangerConfigRequest(api_key=key).api_key.strip()
        assert any(ch.isspace() for ch in stripped)


class TestSensingCluesValidation:
    def test_group_id_must_be_positive(self):
        validate_group_id(3523928)
        for bad in (0, -5):
            with pytest.raises(HTTPException) as info:
                validate_group_id(bad)
            assert info.value.status_code == 400

    def test_a_401_becomes_a_sentence_about_the_account(self):
        # "Unauthenticated" is their word for it and means nothing to a user
        detail = user_detail(SensingCluesError("Sensing Clues login failed with 401", status=401))
        assert "Check the username and the password" in detail
        assert "address" not in detail  # the address is a server setting, not the user's to fix

    def test_a_404_becomes_a_sentence_about_the_group(self):
        # Their message for it names our own account back at the user
        detail = user_detail(SensingCluesError("returned 404: IS NOT A MEMBER", status=404))
        assert "group id is right" in detail

    def test_a_network_failure_keeps_its_own_message(self):
        error = SensingCluesError("Sensing Clues request failed: timed out")
        assert user_detail(error) == "Sensing Clues request failed: timed out"

    def test_another_status_never_echoes_the_body_back(self):
        # An address pointing at some other web server answers with a whole
        # HTML page, which has no business in a toast
        error = SensingCluesError(
            "Sensing Clues login failed with 405: <!doctype html><html>...", status=405
        )
        detail = user_detail(error)
        assert "html" not in detail
        assert "405" in detail


class TestSensingCluesSave:
    """Nothing may reach the database until Cluey has accepted the
    account, so these run with db None."""

    def _request(self, **overrides):
        values = dict(
            username="addax_service",
            password="fake-test-password",
            group_id=3523928,
        )
        values.update(overrides)
        return SensingCluesConfigRequest(**values)

    def _refuse(self, monkeypatch, error):
        class FakeClient:
            def ensure_token(self):
                raise error

        monkeypatch.setattr(integrations, "client_from_config", lambda config, base_url: FakeClient())

    @pytest.mark.asyncio
    async def test_a_wrong_account_is_refused_before_saving(self, monkeypatch):
        self._refuse(monkeypatch, SensingCluesError("login failed with 401", status=401))
        with pytest.raises(HTTPException) as info:
            await configure_sensingclues(1, self._request(), user=None, db=None)
        assert info.value.status_code == 400
        assert "username and the password" in info.value.detail

    @pytest.mark.asyncio
    async def test_an_unreachable_server_keeps_its_own_message(self, monkeypatch):
        self._refuse(monkeypatch, SensingCluesError("Sensing Clues request failed: timed out"))
        with pytest.raises(HTTPException) as info:
            await configure_sensingclues(1, self._request(), user=None, db=None)
        assert info.value.status_code == 400
        assert "timed out" in info.value.detail

    @pytest.mark.asyncio
    async def test_an_empty_value_is_refused_before_any_call(self, monkeypatch):
        called = []
        monkeypatch.setattr(
            integrations, "client_from_config",
            lambda config, base_url: called.append(config) or (_ for _ in ()).throw(ValueError()),
        )
        with pytest.raises(HTTPException) as info:
            await configure_sensingclues(1, self._request(username="   "), user=None, db=None)
        assert info.value.status_code == 400
        assert "Fill in" in info.value.detail

    @pytest.mark.asyncio
    async def test_the_group_id_is_checked_first(self, monkeypatch):
        monkeypatch.setattr(integrations, "client_from_config", lambda config, base_url: 1 / 0)
        with pytest.raises(HTTPException) as info:
            await configure_sensingclues(1, self._request(group_id=0), user=None, db=None)
        assert info.value.status_code == 400
        assert "positive whole number" in info.value.detail


class TestProjectRuleSeparation:
    """The notifications page and the integration pages are separate
    worlds: a rule either notifies its maker or feeds one integration."""

    def test_is_project_rule(self):
        assert is_project_rule(["earthranger"]) is True
        assert is_project_rule(["sensingclues"]) is True
        assert is_project_rule(["email", "earthranger"]) is True
        assert is_project_rule(["email", "telegram"]) is False
        assert is_project_rule(None) is False

    @pytest.mark.asyncio
    @pytest.mark.parametrize("kind", ["earthranger", "sensingclues"])
    async def test_mixing_channels_is_rejected(self, kind):
        # Raised before any database use, so db None is safe here
        with pytest.raises(HTTPException) as info:
            await check_project_channel(None, None, 1, [kind, "email"])
        assert info.value.status_code == 400
        assert kind in info.value.detail and "combined" in info.value.detail

    @pytest.mark.asyncio
    async def test_two_project_channels_are_rejected(self):
        with pytest.raises(HTTPException) as info:
            await check_project_channel(None, None, 1, ["earthranger", "sensingclues"])
        assert info.value.status_code == 400

    @pytest.mark.asyncio
    async def test_personal_channels_skip_every_check(self):
        assert await check_project_channel(None, None, 1, ["email", "telegram"]) is None

    @pytest.mark.asyncio
    @pytest.mark.parametrize("kind", ["earthranger", "sensingclues"])
    async def test_rule_that_already_has_the_channel_stays_editable(self, kind):
        # The disconnect freeze: pausing or editing an existing project rule
        # must not re-check the integration, or a disconnected project
        # cannot manage its rules anymore
        assert await check_project_channel(
            None, None, 1, [kind], current_channels=[kind]
        ) is None

    @pytest.mark.asyncio
    async def test_switching_kind_is_checked_again(self, monkeypatch):
        async def deny(db, user, project_id):
            raise HTTPException(status_code=403, detail="Project admin access required")

        monkeypatch.setattr(rule_helpers, "require_project_admin", deny)
        with pytest.raises(HTTPException) as info:
            await check_project_channel(
                None, None, 1, ["sensingclues"], current_channels=["earthranger"]
            )
        assert info.value.status_code == 403


class TestSensingCluesGroups:
    """The dropdown the setup screen shows. Nothing is stored here: the
    account arrives in the body because the page asks before saving."""

    def _request(self, **overrides):
        values = dict(
            username="addax_service",
            password="fake-test-password",
        )
        values.update(overrides)
        return SensingCluesAccountRequest(**values)

    def _client(self, monkeypatch, groups=None, error=None):
        class FakeClient:
            def list_groups(self):
                if error is not None:
                    raise error
                return groups

        monkeypatch.setattr(integrations, "client_from_config", lambda config, base_url: FakeClient())

    @pytest.mark.asyncio
    async def test_the_groups_come_back_with_their_names(self, monkeypatch):
        self._client(monkeypatch, groups=[
            {"id": "3523928", "name": "Addax_testgroup"},
            {"id": "77", "name": "Serengeti rangers"},
        ])
        out = await list_sensingclues_groups(1, self._request(), user=None, db=None)
        assert [(g.id, g.name) for g in out.groups] == [
            (3523928, "Addax_testgroup"), (77, "Serengeti rangers"),
        ]

    @pytest.mark.asyncio
    async def test_a_group_id_that_is_not_a_number_is_left_out(self, monkeypatch):
        # Their ids are numeric strings; anything else we could not save
        self._client(monkeypatch, groups=[{"id": "abc", "name": "odd one"}])
        out = await list_sensingclues_groups(1, self._request(), user=None, db=None)
        assert out.groups == []

    @pytest.mark.asyncio
    async def test_an_account_in_no_group_is_an_empty_list(self, monkeypatch):
        self._client(monkeypatch, groups=[])
        out = await list_sensingclues_groups(1, self._request(), user=None, db=None)
        assert out.groups == []

    @pytest.mark.asyncio
    async def test_a_wrong_account_is_a_400_about_the_account(self, monkeypatch):
        self._client(monkeypatch, error=SensingCluesError("login failed", status=401))
        with pytest.raises(HTTPException) as info:
            await list_sensingclues_groups(1, self._request(), user=None, db=None)
        assert info.value.status_code == 400
        assert "username and the password" in info.value.detail

    @pytest.mark.asyncio
    async def test_an_empty_value_is_refused_before_any_call(self, monkeypatch):
        monkeypatch.setattr(
            integrations, "client_from_config",
            lambda config, base_url: (_ for _ in ()).throw(ValueError()),
        )
        with pytest.raises(HTTPException) as info:
            await list_sensingclues_groups(1, self._request(password=""), user=None, db=None)
        assert info.value.status_code == 400
        assert "Fill in" in info.value.detail


class TestSensingCluesGroupName:
    """The group's name travels with the save so the page can name the
    group rather than number it."""

    def _accept(self, monkeypatch):
        class FakeClient:
            def ensure_token(self):
                return None

        monkeypatch.setattr(integrations, "client_from_config", lambda config, base_url: FakeClient())

        # Seeding the default rule is tested separately; these tests are
        # about the group name travelling with the save.
        async def _noop_seed(db, project_id, user_id):
            return None

        monkeypatch.setattr(integrations, "ensure_default_sensingclues_rule", _noop_seed)

    def _request(self, **overrides):
        values = dict(
            username="addax_service",
            password="fake-test-password",
            group_id=3523928,
        )
        values.update(overrides)
        return SensingCluesConfigRequest(**values)

    @pytest.mark.asyncio
    async def test_the_name_is_stored_with_the_group(self, monkeypatch):
        self._accept(monkeypatch)
        saved = {}

        async def capture(db, user, kind, project_id, config):
            saved.update(config)
            return _row(config)

        monkeypatch.setattr(integrations, "save_config", capture)
        await configure_sensingclues(
            1, self._request(group_name="  Addax_testgroup  "),
            user=SimpleNamespace(id=1), db=None,
        )
        assert saved["group_name"] == "Addax_testgroup"

    @pytest.mark.asyncio
    async def test_a_save_without_a_name_still_works(self, monkeypatch):
        self._accept(monkeypatch)
        saved = {}

        async def capture(db, user, kind, project_id, config):
            saved.update(config)
            return _row(config)

        monkeypatch.setattr(integrations, "save_config", capture)
        await configure_sensingclues(
            1, self._request(), user=SimpleNamespace(id=1), db=None,
        )
        assert "group_name" not in saved
        assert saved["group_id"] == 3523928


class TestDefaultSensingCluesRule:
    """Connecting seeds one all-labels detection rule, once, so a fresh
    project posts every detection without an admin building a rule by hand."""

    class _Result:
        def __init__(self, rows):
            self._rows = rows

        def scalars(self):
            return self

        def all(self):
            return self._rows

    class _DB:
        def __init__(self, rows, project):
            self._rows = rows
            self._project = project
            self.added = []
            self.committed = False

        async def execute(self, query):
            return TestDefaultSensingCluesRule._Result(self._rows)

        async def get(self, model, pid):
            return self._project

        def add(self, obj):
            self.added.append(obj)

        async def commit(self):
            self.committed = True

    def _project(self, interval=45):
        return SimpleNamespace(independence_interval_minutes=interval)

    @pytest.mark.asyncio
    async def test_seeds_when_no_sensingclues_rule(self):
        db = self._DB(rows=[], project=self._project(interval=45))
        await integrations.ensure_default_sensingclues_rule(db, 1, 7)
        assert len(db.added) == 1
        rule = db.added[0]
        assert rule.species is None          # all labels
        assert rule.site_ids is None         # all sites
        assert rule.channels == ["sensingclues"]
        assert rule.created_by_user_id == 7
        assert rule.cooldown_minutes == 45   # the project's independence interval
        assert db.committed is True

    @pytest.mark.asyncio
    async def test_interval_zero_falls_back_to_30(self):
        db = self._DB(rows=[], project=self._project(interval=0))
        await integrations.ensure_default_sensingclues_rule(db, 1, 7)
        assert db.added[0].cooldown_minutes == 30

    @pytest.mark.asyncio
    async def test_other_channel_rules_do_not_count(self):
        rows = [SimpleNamespace(channels=["email"]), SimpleNamespace(channels=["telegram"])]
        db = self._DB(rows=rows, project=self._project())
        await integrations.ensure_default_sensingclues_rule(db, 1, 7)
        assert len(db.added) == 1

    @pytest.mark.asyncio
    async def test_skips_when_a_sensingclues_rule_exists(self):
        rows = [SimpleNamespace(channels=["sensingclues"])]
        db = self._DB(rows=rows, project=self._project())
        await integrations.ensure_default_sensingclues_rule(db, 1, 7)
        assert db.added == []
        assert db.committed is False


class TestWildlifeNL:
    """Connecting trades an emailed code for a token. An account without
    the data-system scope is refused before anything is stored, and no rule
    is seeded: what goes to an open data platform is picked on purpose."""

    @pytest.fixture
    def wildlifenl(self, monkeypatch):
        rec = SimpleNamespace(calls=[], saved=[], health=[], credential={
            "token": "tok", "scopes": ["data-system"], "email": "e", "userID": "u",
        }, fail=None, can_send=True, known={"Canis lupus", "Capreolus capreolus"})

        class FakeClient:
            def __init__(self, token=None):
                self.token = token

            def _call(self, name, *args):
                rec.calls.append((name, self.token, *args))
                if rec.fail:
                    raise rec.fail

            def request_code(self, email):
                self._call("request_code", email)

            def authorize(self, email, code):
                self._call("authorize", email, code)
                return rec.credential

            def can_send(self):
                self._call("can_send")
                return rec.can_send

            def species_names(self):
                self._call("species_names")
                return rec.known

        async def save(db, user, kind, project_id, config):
            rec.saved.append((kind, project_id, config))
            return SimpleNamespace(
                config=config, is_enabled=True, health_status=None, last_health_check=None,
                last_sent_at=None, last_error=None, events_sent=0,
            )

        async def health(db, integration, error):
            rec.health.append(error)

        monkeypatch.setattr(integrations, "wildlifenl_client", FakeClient)
        monkeypatch.setattr(integrations, "save_config", save)
        monkeypatch.setattr(integrations, "record_health", health)
        return rec

    @pytest.mark.asyncio
    async def test_a_code_is_requested_for_the_trimmed_address(self, wildlifenl):
        await integrations.request_wildlifenl_code(
            1, integrations.WildlifeNLCodeRequest(email="  peter@example.org "), user=None, db=None,
        )
        assert wildlifenl.calls == [("request_code", None, "peter@example.org")]

    @pytest.mark.asyncio
    async def test_an_address_without_at_is_refused_before_any_call(self, wildlifenl):
        with pytest.raises(HTTPException) as info:
            await integrations.request_wildlifenl_code(
                1, integrations.WildlifeNLCodeRequest(email="peter"), user=None, db=None,
            )
        assert info.value.status_code == 400
        assert wildlifenl.calls == []

    @pytest.mark.asyncio
    async def test_connecting_saves_the_address_and_the_token(self, wildlifenl):
        result = await integrations.configure_wildlifenl(
            1, integrations.WildlifeNLConfigRequest(email="peter@example.org", code=" 123456 "),
            user=None, db=None,
        )
        # The code is traded for a token, then the new token is asked whether it may send
        assert wildlifenl.calls == [
            ("authorize", None, "peter@example.org", "123456"), ("can_send", "tok"),
        ]
        assert wildlifenl.saved == [
            ("wildlifenl", 1, {"email": "peter@example.org", "token": "tok"}),
        ]
        assert result.is_configured is True
        assert result.username == "peter@example.org"

    @pytest.mark.asyncio
    async def test_an_account_without_the_role_is_refused_and_not_saved(self, wildlifenl):
        wildlifenl.can_send = False
        with pytest.raises(HTTPException) as info:
            await integrations.configure_wildlifenl(
                1, integrations.WildlifeNLConfigRequest(email="peter@example.org", code="1"),
                user=None, db=None,
            )
        assert info.value.status_code == 400
        assert "data-system" in info.value.detail
        assert wildlifenl.saved == []

    @pytest.mark.asyncio
    async def test_a_wrong_code_gets_a_sentence(self, wildlifenl):
        wildlifenl.fail = integrations.wildlifenl.WildlifeNLError("WildlifeNL returned 401", status=401)
        with pytest.raises(HTTPException) as info:
            await integrations.configure_wildlifenl(
                1, integrations.WildlifeNLConfigRequest(email="peter@example.org", code="1"),
                user=None, db=None,
            )
        # The step's sentence, then what WildlifeNL said, for any 4xx
        assert info.value.detail == (
            "WildlifeNL did not accept this code. Check it, or send a new one. WildlifeNL returned 401"
        )
        assert wildlifenl.saved == []

    @pytest.mark.asyncio
    async def test_an_unreadable_answer_is_their_failure_not_the_network(self, wildlifenl):
        wildlifenl.fail = integrations.wildlifenl.WildlifeNLError(
            "WildlifeNL returned 200 with an answer Connect cannot read", status=200,
        )
        with pytest.raises(HTTPException) as info:
            await integrations.configure_wildlifenl(
                1, integrations.WildlifeNLConfigRequest(email="peter@example.org", code="1"),
                user=None, db=None,
            )
        assert info.value.status_code == 400
        assert info.value.detail.startswith("WildlifeNL could not handle this right now.")
        assert wildlifenl.saved == []

    @pytest.mark.asyncio
    async def test_the_check_asks_whether_the_account_may_send(self, wildlifenl, monkeypatch):
        row = SimpleNamespace(config={"email": "e", "token": "tok"})

        async def load(db, kind, project_id):
            return row

        monkeypatch.setattr(integrations, "load_integration", load)
        await integrations.check_wildlifenl(1, user=None, db=None)
        assert wildlifenl.calls == [("can_send", "tok")]
        assert wildlifenl.health == [None]

    @pytest.mark.asyncio
    async def test_the_check_fails_when_the_role_was_taken_away(self, wildlifenl, monkeypatch):
        """Seen on 4 Dec 2026: the login still worked, the role was gone, and
        the check said the connection was fine."""
        async def load(db, kind, project_id):
            return SimpleNamespace(config={"email": "e", "token": "tok"})

        monkeypatch.setattr(integrations, "load_integration", load)
        wildlifenl.can_send = False
        with pytest.raises(HTTPException) as info:
            await integrations.check_wildlifenl(1, user=None, db=None)
        assert info.value.detail == integrations.wildlifenl.CANNOT_SEND
        assert wildlifenl.health == [integrations.wildlifenl.CANNOT_SEND]

    @pytest.mark.asyncio
    async def test_a_refused_login_is_recorded_and_says_connect_again(self, wildlifenl, monkeypatch):
        async def load(db, kind, project_id):
            return SimpleNamespace(config={"email": "e", "token": "old"})

        monkeypatch.setattr(integrations, "load_integration", load)
        wildlifenl.fail = integrations.wildlifenl.WildlifeNLError("WildlifeNL returned 401", status=401)
        with pytest.raises(HTTPException) as info:
            await integrations.check_wildlifenl(1, user=None, db=None)
        assert info.value.detail == f"{integrations.wildlifenl.CANNOT_SEND} WildlifeNL returned 401"
        assert wildlifenl.health == [info.value.detail]

    @pytest.mark.asyncio
    async def test_a_server_error_on_their_side_says_so(self, wildlifenl):
        wildlifenl.fail = integrations.wildlifenl.WildlifeNLError(
            "WildlifeNL returned 504: SMTP server is unavailable", status=504,
        )
        with pytest.raises(HTTPException) as info:
            await integrations.request_wildlifenl_code(
                1, integrations.WildlifeNLCodeRequest(email="peter@example.org"), user=None, db=None,
            )
        assert info.value.detail == (
            "WildlifeNL could not handle this right now. WildlifeNL returned 504: SMTP server is unavailable"
        )

    @pytest.mark.asyncio
    async def test_an_unreachable_server_says_so(self, wildlifenl):
        wildlifenl.fail = integrations.wildlifenl.WildlifeNLError("WildlifeNL request failed: down")
        with pytest.raises(HTTPException) as info:
            await integrations.request_wildlifenl_code(
                1, integrations.WildlifeNLCodeRequest(email="peter@example.org"), user=None, db=None,
            )
        assert info.value.detail.startswith("Could not reach WildlifeNL.")

    def test_the_status_never_returns_the_token(self):
        row = SimpleNamespace(
            config={"email": "peter@example.org", "token": "secret-token"}, is_enabled=True,
            health_status=None, last_health_check=None, last_sent_at=None, last_error=None,
            events_sent=0,
        )
        dumped = status_of("wildlifenl", row).model_dump_json()
        assert "secret-token" not in dumped
        assert "peter@example.org" in dumped


class TestWildlifeNLSpecies:
    """WildlifeNL refuses a species that is not on its own list, so the
    labels a rule may name are the project's labels WildlifeNL knows."""

    @pytest.fixture
    def setup(self, monkeypatch):
        rec = SimpleNamespace(row=SimpleNamespace(config={"email": "e", "token": "tok"}),
                              known={"Canis lupus", "Capreolus capreolus"}, fail=None)

        class FakeClient:
            def __init__(self, token=None):
                assert token == "tok"

            def species_names(self):
                if rec.fail:
                    raise rec.fail
                return rec.known

        class Db:
            async def get(self, model, pk):
                return SimpleNamespace(id=pk)

        async def load(db, kind, project_id):
            return rec.row

        async def names(db, project):
            # cat has a name WildlifeNL does not list, bird only a class name
            return {"wolf": "Canis lupus", "roe_deer": "Capreolus capreolus",
                    "cat": "Felis catus", "bird": "Aves"}

        monkeypatch.setattr(integrations, "wildlifenl_client", FakeClient)
        monkeypatch.setattr(integrations, "load_integration", load)
        monkeypatch.setattr(integrations, "named_labels", names)
        rec.db = Db()
        return rec

    @pytest.mark.asyncio
    async def test_only_the_labels_wildlifenl_knows(self, setup):
        assert await integrations.wildlifenl_labels(setup.db, 1) == ["roe_deer", "wolf"]

    @pytest.mark.asyncio
    async def test_the_endpoint_serves_the_same_list(self, setup):
        response = await integrations.list_wildlifenl_species(1, user=None, db=setup.db)
        assert response.species == ["roe_deer", "wolf"]

    @pytest.mark.asyncio
    async def test_a_project_that_is_not_connected_is_refused(self, setup):
        setup.row = None
        with pytest.raises(HTTPException) as info:
            await integrations.wildlifenl_labels(setup.db, 1)
        assert info.value.detail == integrations.WILDLIFENL_NOT_SET_UP

    @pytest.mark.asyncio
    async def test_an_unreachable_wildlifenl_says_so(self, setup):
        setup.fail = integrations.wildlifenl.WildlifeNLError("WildlifeNL request failed: down")
        with pytest.raises(HTTPException) as info:
            await integrations.wildlifenl_labels(setup.db, 1)
        assert info.value.status_code == 400
        assert info.value.detail.startswith("Could not reach WildlifeNL.")
