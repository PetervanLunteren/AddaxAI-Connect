"""Species names and taxon ids in the exports (shared/label_names.py).

The species column is the stored label, the stable key. common_name is the
name the project shows, and Camtrap DP gets the names per language.
"""
import json
import os
import sys
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

_api = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "services", "api"))
if _api not in sys.path:
    sys.path.insert(0, _api)

from shared.classification_models import DEEPFAUNE_ID, taxonomy  # noqa: E402
from shared.label_names import label_names  # noqa: E402

AMS = ZoneInfo("Europe/Amsterdam")


def _project(label_language="original"):
    return SimpleNamespace(
        id=4, name="Écrins", description=None,
        classification_model=DEEPFAUNE_ID, label_language=label_language,
    )


def _taxonomic(label_language, species=("wolf",)):
    from routers.export import _build_datapackage_json

    package = json.loads(_build_datapackage_json(
        _project(label_language), [], [], set(species), taxonomy(DEEPFAUNE_ID), AMS,
    ))
    return {entry["scientificName"]: entry for entry in package["taxonomic"]}


class TestCamtrapDatapackage:
    def test_english_only_for_the_original_names(self):
        wolf = _taxonomic("original")["Canis lupus"]
        assert wolf["vernacularNames"] == {"eng": "wolf"}

    def test_the_projects_language_next_to_english(self):
        # ISO 639-3 codes, as Camtrap DP asks.
        wolf = _taxonomic("fr")["Canis lupus"]
        assert wolf["vernacularNames"] == {"eng": "wolf", "fra": "Loup"}

    def test_the_taxon_id_of_the_model_file(self):
        assert _taxonomic("original")["Canis lupus"]["taxonID"] == "col:QLXL"

    def test_a_label_the_model_does_not_know(self):
        # A label a person typed: no id, no name in the project's language.
        entry = _taxonomic("fr", species=("pine_marten",))["pine_marten"]
        assert entry["vernacularNames"] == {"eng": "pine marten"}
        assert "taxonID" not in entry


def _image(**fields):
    values = dict(
        uuid="img-1", filename="a.jpg", camera_id=1, deployment_id=1,
        gps_lat=None, gps_lon=None, is_verified=False, tags=None,
        human_observations=[], detections=[],
        captured_at=datetime(2026, 5, 10, 14, 28), image_metadata=None,
    )
    values.update(fields)
    return SimpleNamespace(**values)


def _observation_rows(label_language, images):
    from routers.export import _build_observation_rows

    headers, rows = _build_observation_rows(
        images, {1: "CAM-1"}, {1: (10, "North gate")}, taxonomy(DEEPFAUNE_ID),
        label_names(DEEPFAUNE_ID, label_language), "DeepFaune", 0.5, None, AMS,
    )
    assert all(len(row) == len(headers) for row in rows)
    return [dict(zip(headers, row)) for row in rows]


class TestObservationRows:
    def _images(self):
        detection = SimpleNamespace(
            confidence=0.9, category="animal",
            classifications=[SimpleNamespace(species="red_deer", confidence=0.8)],
        )
        human = SimpleNamespace(species="wolf", count=2, sex="female", life_stage="adult", behavior="foraging")
        return [
            _image(uuid="ai", detections=[detection]),
            _image(uuid="human", is_verified=True, human_observations=[human]),
            _image(uuid="blank"),
        ]

    def test_common_name_comes_right_after_species(self):
        from routers.export import _build_observation_rows

        headers, _ = _build_observation_rows([], {}, {}, {}, {}, "DeepFaune", 0.5, None, AMS)
        assert headers[headers.index("species") + 1] == "common_name"

    def test_the_original_names(self):
        rows = {row["image_uuid"]: row for row in _observation_rows("original", self._images())}
        assert (rows["ai"]["species"], rows["ai"]["common_name"]) == ("red_deer", "Red deer")
        assert (rows["human"]["species"], rows["human"]["common_name"]) == ("wolf", "Wolf")
        assert (rows["blank"]["species"], rows["blank"]["common_name"]) == ("blank", "Blank")

    def test_the_projects_language_and_the_label_stays(self):
        rows = {row["image_uuid"]: row for row in _observation_rows("fr", self._images())}
        assert (rows["ai"]["species"], rows["ai"]["common_name"]) == ("red_deer", "Cerf")
        assert rows["ai"]["scientific_name"] == "Cervus elaphus"
        assert (rows["human"]["species"], rows["human"]["common_name"]) == ("wolf", "Loup")
        assert (rows["blank"]["species"], rows["blank"]["common_name"]) == ("blank", "Vide")
