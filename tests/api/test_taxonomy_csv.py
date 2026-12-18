"""A project's taxonomy mapping: the CSV parser, the per-project label list,
and the per-project relabel on upload.

The parser is pure. The endpoints need a database, so they are tested with
small stand-ins or on their source, like the other API tests; the full flow
is covered by the dev server checks.
"""
import inspect
import os
import sys
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

_api = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "services", "api"))
if _api not in sys.path:
    sys.path.insert(0, _api)

from utils.taxonomy_csv import MAX_LABEL_LENGTH, MAX_UNKNOWN_SHOWN, parse_taxonomy_csv  # noqa: E402
from shared.classification_models import DEEPFAUNE_ID, SPECIESNET_ID  # noqa: E402


class TestParseTaxonomyCsv:
    def test_rows_with_lowercased_latin(self):
        text = "latin,common\nVulpes Vulpes,Red fox\ncanidae,unknown canid\n"
        assert parse_taxonomy_csv(text) == [("vulpes vulpes", "Red fox"), ("canidae", "unknown canid")]

    def test_bom_header_case_and_extra_columns(self):
        text = "﻿Latin, COMMON ,original_latin,notes\naves,bird,,x\n"
        assert parse_taxonomy_csv(text) == [("aves", "bird")]

    def test_missing_column(self):
        with pytest.raises(ValueError, match="'latin' and 'common'"):
            parse_taxonomy_csv("latin,name\naves,bird\n")

    def test_empty_file(self):
        with pytest.raises(ValueError, match="empty"):
            parse_taxonomy_csv("")

    def test_no_data_rows(self):
        with pytest.raises(ValueError, match="no data rows"):
            parse_taxonomy_csv("latin,common\n")

    def test_empty_values(self):
        with pytest.raises(ValueError, match="Row 2: empty 'latin'"):
            parse_taxonomy_csv("latin,common\n,bird\n")
        with pytest.raises(ValueError, match="Row 2: empty 'common'"):
            parse_taxonomy_csv("latin,common\naves,\n")

    def test_duplicate_latin(self):
        with pytest.raises(ValueError, match="Row 3: duplicate latin value 'aves'"):
            parse_taxonomy_csv("latin,common\naves,bird\nAves,other bird\n")

    def test_a_value_longer_than_the_column_is_refused(self):
        with pytest.raises(ValueError, match=f"Row 2: a value is longer than {MAX_LABEL_LENGTH}"):
            parse_taxonomy_csv("latin,common\naves," + "x" * (MAX_LABEL_LENGTH + 1) + "\n")

    def test_the_users_own_label_wins_over_the_speciesnet_name(self):
        # The mapper's download: common is SpeciesNet's name, original_common
        # the label the user typed.
        text = (
            "latin,common,original_latin,original_common\n"
            "canidae,canidae family,,unknown canid\n"
            "canis lupus,grey wolf,,wolf\n"
            "aves,bird,,\n"
        )
        assert parse_taxonomy_csv(text) == [
            ("canidae", "unknown canid"),
            ("canis lupus", "wolf"),
            ("aves", "bird"),
        ]

    @pytest.mark.parametrize("label", ["blank", "Blank", "empty", "false_detection", "False detection", "vide"])
    def test_a_word_for_no_animal_cannot_be_a_label(self, label):
        # Every bird would be an empty box, without any error.
        with pytest.raises(ValueError, match="Row 3: .* cannot be a label"):
            parse_taxonomy_csv(f"latin,common\ncanis lupus,wolf\naves,{label}\n")

    def test_one_label_on_several_rows_is_fine(self):
        text = "latin,common\naccipitridae,bird of prey\nfalconidae,bird of prey\n"
        assert len(parse_taxonomy_csv(text)) == 2

    def test_names_speciesnet_does_not_know_are_all_listed(self):
        text = "latin,common\nvulpes vulpse,red fox\naves,bird\ncanidea,unknown canid\n"
        with pytest.raises(ValueError) as exc:
            parse_taxonomy_csv(text)
        assert str(exc.value).split("\n") == [
            "SpeciesNet does not know these names",
            "Row 2, 'vulpes vulpse'",
            "Row 4, 'canidea'",
        ]

    def test_a_long_list_of_unknown_names_is_cut(self):
        text = "latin,common\n" + "".join(f"nope{i},x\n" for i in range(MAX_UNKNOWN_SHOWN + 3))
        with pytest.raises(ValueError) as exc:
            parse_taxonomy_csv(text)
        lines = str(exc.value).split("\n")
        assert len(lines) == MAX_UNKNOWN_SHOWN + 2
        assert lines[-1] == "and 3 more"

    def test_both_names_of_the_even_toed_order_are_one_row(self):
        assert parse_taxonomy_csv("latin,common\nCetartiodactyla,hoofed animal\n") == [
            ("artiodactyla", "hoofed animal")
        ]
        with pytest.raises(ValueError, match="Row 3: duplicate latin value 'artiodactyla'"):
            parse_taxonomy_csv("latin,common\nartiodactyla,a\ncetartiodactyla,b\n")


class _Result:
    def __init__(self, value=None, rows=None):
        self._value, self._rows = value, rows or []

    def scalar_one_or_none(self):
        return self._value

    def scalar_one(self):
        return self._value

    def all(self):
        return self._rows


class _Db:
    """Answers every query with the same result."""
    def __init__(self, result):
        self.result = result

    async def execute(self, _query):
        return self.result


class TestCreateProjectCsvRule:
    """The CSV is required for SpeciesNet and refused for any other model, before any write."""

    @pytest.fixture
    def create(self, monkeypatch):
        from routers import projects

        def run(model, **fields):
            # The model fits unless the test says otherwise
            monkeypatch.setattr(projects, "check_model", lambda m: None)
            db = _Db(_Result(SimpleNamespace(timezone="Europe/Amsterdam")))
            data = projects.ProjectCreate(name="Park", classification_model=model, **fields)
            return projects.create_project(data, db=db, current_user=SimpleNamespace(is_superuser=True))

        return run

    @pytest.mark.asyncio
    async def test_unknown_model_is_refused(self, create):
        with pytest.raises(HTTPException) as exc:
            await create("nope")
        assert exc.value.status_code == 400
        assert "Unknown classification model" in exc.value.detail

    @pytest.mark.asyncio
    async def test_a_model_that_does_not_fit_is_refused(self, monkeypatch):
        from routers import projects

        monkeypatch.setattr(projects, "check_model", lambda m: "Not enough memory")
        db = _Db(_Result(SimpleNamespace(timezone="Europe/Amsterdam")))
        data = projects.ProjectCreate(name="Park", classification_model=DEEPFAUNE_ID)
        with pytest.raises(HTTPException) as exc:
            await projects.create_project(data, db=db, current_user=SimpleNamespace(is_superuser=True))
        assert exc.value.status_code == 400
        assert exc.value.detail == "Not enough memory"

    @pytest.mark.asyncio
    async def test_speciesnet_needs_a_csv(self, create):
        with pytest.raises(HTTPException) as exc:
            await create(SPECIESNET_ID)
        assert exc.value.status_code == 400
        assert "required" in exc.value.detail

    @pytest.mark.asyncio
    async def test_speciesnet_refuses_a_bad_csv(self, create):
        with pytest.raises(HTTPException) as exc:
            await create(SPECIESNET_ID, taxonomy_csv="latin,name\naves,bird\n")
        assert exc.value.status_code == 400
        assert "'latin' and 'common'" in exc.value.detail

    @pytest.mark.asyncio
    async def test_a_fixed_model_refuses_a_csv(self, create):
        with pytest.raises(HTTPException) as exc:
            await create(DEEPFAUNE_ID, taxonomy_csv="latin,common\naves,bird\n")
        assert exc.value.status_code == 400
        assert "only used by SpeciesNet" in exc.value.detail

    def test_csv_is_written_in_the_same_commit(self):
        from routers import projects

        source = inspect.getsource(projects.create_project)
        assert source.index("replace_project_taxonomy(") < source.index("await db.commit()")
        assert source.count("await db.commit()") == 1


class TestAvailableSpecies:
    @pytest.mark.asyncio
    async def test_speciesnet_lists_the_project_labels_plus_the_fallback(self):
        from routers import species

        # One stand-in answers both queries: the project's model, then the rows
        db = _Db(_Result(SPECIESNET_ID, rows=[("wolf",), ("bird",)]))
        response = await species.get_available_species(
            project_id=3, accessible_project_ids=[3], db=db, current_user=None,
        )
        assert response.model == SPECIESNET_ID
        assert response.kind == "speciesnet"
        assert response.species == ["bird", "unknown animal", "wolf"]

    @pytest.mark.asyncio
    async def test_a_fixed_model_lists_its_catalog_labels(self):
        from routers import species

        db = _Db(_Result(DEEPFAUNE_ID))
        response = await species.get_available_species(
            project_id=3, accessible_project_ids=[3], db=db, current_user=None,
        )
        assert response.kind == "fixed"
        assert "red_deer" in response.species and len(response.species) == 38

    @pytest.mark.asyncio
    async def test_a_fixed_model_does_not_offer_its_nothing_here_class(self):
        from routers import species

        db = _Db(_Result("HWI-ADS-v1"))
        response = await species.get_available_species(
            project_id=3, accessible_project_ids=[3], db=db, current_user=None,
        )
        assert "false_detection" not in response.species and len(response.species) == 14

    @pytest.mark.asyncio
    async def test_other_projects_are_refused(self, monkeypatch):
        from routers import species

        with pytest.raises(HTTPException) as exc:
            await species.get_available_species(
                project_id=4, accessible_project_ids=[3], db=None, current_user=None,
            )
        assert exc.value.status_code == 403

    def test_speciesnet_query_is_scoped_to_the_project(self):
        from routers import species

        assert "TaxonomyMapping.project_id == project_id" in inspect.getsource(species.get_available_species)


class TestUploadScope:
    def test_relabel_touches_only_this_project(self):
        from routers import project_taxonomy

        source = inspect.getsource(project_taxonomy.upload_project_taxonomy)
        assert "Camera.project_id == project_id" in source
        assert "Image.is_verified == False" in source

    def test_the_response_reports_counts_only(self):
        # Rules are private to their owner: the admin gets numbers and label
        # names, never whose rule it was.
        from routers import project_taxonomy
        from utils.label_changes import LabelChangeImpact

        fields = set(project_taxonomy.TaxonomyUploadResponse.model_fields)
        assert fields == {"count", "entries", "reprocessed_count", "impact"}
        assert set(LabelChangeImpact.model_fields) == {
            "labels", "rules_updated", "rules_deleted", "users_emailed",
        }


class TestUploadConfirm:
    """A label that leaves the list is removed from rules and thresholds,
    but only after the admin confirmed it. The rule itself is tested in
    test_label_changes; this pins where the upload calls it."""

    def _source(self) -> str:
        from routers import project_taxonomy

        return inspect.getsource(project_taxonomy.upload_project_taxonomy)

    def test_the_check_comes_before_the_first_write(self):
        source = self._source()
        check = source.index("await confirm_or_refuse(")
        assert source.index("parse_taxonomy_csv(text)") < check
        assert check < source.index("await replace_project_taxonomy(")
        assert "confirmed=confirm" in source

    def test_confirm_is_off_unless_the_request_sets_it(self):
        from routers import project_taxonomy

        default = inspect.signature(project_taxonomy.upload_project_taxonomy).parameters["confirm"].default
        assert default.default is False

    def test_the_cleanup_is_in_the_same_commit_and_the_emails_after_it(self):
        source = self._source()
        cleanup = source.index("clean_gone_labels(db, project, labels, current_user, apply=True)")
        commit = source.index("await db.commit()")
        assert source.index("await replace_project_taxonomy(") < cleanup < commit
        assert commit < source.index("await send_label_change_emails(")
        assert source.count("await db.commit()") == 1
