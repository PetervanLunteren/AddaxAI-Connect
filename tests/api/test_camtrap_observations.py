"""The Camtrap DP tables: every column of the standard, in its order, with
values the standard allows.

The R package camtrapdp goes by position. An export without the empty columns
was read without an error, with a fox whose scientific name was "1".
"""
import csv
import io
import os
import sys
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

# Add API service to path so we can import the modules directly
_api = os.path.join(os.path.dirname(__file__), "..", "..", "services", "api")
_api = os.path.abspath(_api)
if _api not in sys.path:
    sys.path.insert(0, _api)


def _entry(uuid: str, is_verified: bool, human_observations=(), detections=()) -> dict:
    image = SimpleNamespace(
        uuid=uuid,
        is_verified=is_verified,
        human_observations=list(human_observations),
        detections=list(detections),
    )
    return {"image": image, "deployment_id": 1, "timestamp": datetime(2026, 5, 10, 14, 28)}


def _observations(entries: list) -> tuple[dict, set]:
    """The rows by observationID, and the species of the package."""
    from routers.export import _build_observations_csv

    content, species = _build_observations_csv(
        entries,
        taxonomy_lookup={"fox": {"scientific_name": "Vulpes vulpes"}},
        classifier="DeepFaune",
        detection_threshold=0.5,
        classification_thresholds=None,
        tz=ZoneInfo("Europe/Amsterdam"),
    )
    rows = csv.DictReader(io.StringIO(content), strict=True)
    return {row["observationID"]: row for row in rows}, species


def _rows() -> dict:
    """One row of each kind (human, AI, blank), by observationID."""
    human = SimpleNamespace(
        id=1, species="fox", count=2, sex="female", life_stage="adult", behavior="foraging",
    )
    detection = SimpleNamespace(
        id=7,
        confidence=0.9,
        category="animal",
        classifications=[SimpleNamespace(species="wolf", confidence=0.8)],
        bbox={"normalized": [0.1, 0.2, 0.3, 0.4]},
    )
    rows, _species = _observations([
        _entry("img-human", True, human_observations=[human]),
        _entry("img-ai", False, detections=[detection]),
        _entry("img-blank", False),
    ])
    return rows


def test_every_row_has_a_value_for_every_column():
    rows = _rows()
    assert set(rows) == {"obs-human-1", "obs-ai-7", "obs-blank-img-blank"}
    for observation_id, row in rows.items():
        # DictReader puts extra values under None and fills missing ones with None
        assert None not in row, observation_id
        assert None not in row.values(), observation_id


def test_a_blank_row_has_its_values_in_the_right_columns():
    blank = _rows()["obs-blank-img-blank"]
    assert blank["observationType"] == "blank"
    assert blank["sex"] == ""
    assert blank["classificationMethod"] == "machine"
    assert blank["bboxY"] == ""
    assert blank["observationComments"] == "MegaDetector v1000, not reviewed"


def test_a_row_has_its_values_in_the_right_columns():
    human = _rows()["obs-human-1"]
    assert (human["scientificName"], human["count"]) == ("Vulpes vulpes", "2")
    assert (human["sex"], human["lifeStage"], human["behavior"]) == ("female", "adult", "foraging")
    ai = _rows()["obs-ai-7"]
    assert (ai["scientificName"], ai["classificationProbability"]) == ("wolf", "0.8")
    assert [ai[f"bbox{side}"] for side in ("X", "Y", "Width", "Height")] == ["0.1", "0.2", "0.3", "0.4"]


@pytest.mark.parametrize("label, observation_type", [("person", "human"), ("vehicle", "vehicle")])
def test_a_person_or_vehicle_is_the_same_row_before_and_after_a_check(label, observation_type):
    seen = SimpleNamespace(
        id=1, species=label, count=1, sex="unknown", life_stage="unknown", behavior="unknown",
    )
    detection = SimpleNamespace(id=7, confidence=0.9, category=label, classifications=[], bbox={})
    rows, species = _observations([
        _entry("img-checked", True, human_observations=[seen]),
        _entry("img-ai", False, detections=[detection]),
    ])
    for row in rows.values():
        assert row["observationType"] == observation_type
        assert row["scientificName"] == ""
    assert species == set()


def test_unknown_is_an_empty_cell():
    """The standard has no "unknown" for sex and life stage."""
    seen = SimpleNamespace(
        id=1, species="fox", count=1, sex="unknown", life_stage="unknown", behavior="unknown",
    )
    detection = SimpleNamespace(id=7, confidence=0.9, category="animal", classifications=[], bbox={})
    rows, _species = _observations([
        _entry("img-human", True, human_observations=[seen]),
        _entry("img-ai", False, detections=[detection]),
    ])
    for row in rows.values():
        assert (row["sex"], row["lifeStage"], row["behavior"]) == ("", "", "")


def test_the_tables_have_the_columns_of_the_standard():
    """The field names of the three table schemas of Camtrap DP 1.0, in order."""
    from routers.export import _build_deployments_csv, _build_media_csv

    tz = ZoneInfo("Europe/Amsterdam")
    media, _entries = _build_media_csv([], {}, {}, tz, include_media=False)
    assert _build_deployments_csv([], tz).strip() == (
        "deploymentID,locationID,locationName,latitude,longitude,coordinateUncertainty,"
        "deploymentStart,deploymentEnd,setupBy,cameraID,cameraModel,cameraDelay,cameraHeight,"
        "cameraDepth,cameraTilt,cameraHeading,detectionDistance,timestampIssues,baitUse,"
        "featureType,habitat,deploymentGroups,deploymentTags,deploymentComments"
    )
    assert media.strip() == (
        "mediaID,deploymentID,captureMethod,timestamp,filePath,filePublic,fileName,"
        "fileMediatype,exifData,favorite,mediaComments"
    )
    assert ",".join(_rows()["obs-ai-7"]) == (
        "observationID,deploymentID,mediaID,eventID,eventStart,eventEnd,observationLevel,"
        "observationType,cameraSetupType,scientificName,count,lifeStage,sex,behavior,"
        "individualID,individualPositionRadius,individualPositionAngle,individualSpeed,"
        "bboxX,bboxY,bboxWidth,bboxHeight,classificationMethod,classifiedBy,"
        "classificationTimestamp,classificationProbability,observationTags,observationComments"
    )


def test_a_value_for_a_column_the_standard_does_not_have_fails():
    from routers.export import MEDIA_COLUMNS, _camtrap_dp_table

    with pytest.raises(ValueError, match="mediaId"):
        _camtrap_dp_table(MEDIA_COLUMNS, [{"mediaId": "1"}])


def _box(detection_id: int, species: str, confidence: float = 0.9) -> SimpleNamespace:
    return SimpleNamespace(
        id=detection_id, confidence=0.9, category="animal",
        classifications=[SimpleNamespace(species=species, confidence=confidence)],
        bbox={"normalized": [0.1, 0.2, 0.3, 0.4]},
    )


def test_a_box_without_an_animal_is_no_observation():
    """The species model saw no animal in the box. A photo with only such
    boxes is a blank photo, and next to a real animal the box is left out."""
    rows, species = _observations([
        _entry("img-mound", False, detections=[_box(1, "blank")]),
        _entry("img-both", False, detections=[_box(2, "false_detection"), _box(3, "fox")]),
    ])
    assert set(rows) == {"obs-blank-img-mound", "obs-ai-3"}
    assert rows["obs-blank-img-mound"]["observationType"] == "blank"
    assert species == {"fox"}


def test_the_observations_table_leaves_such_a_box_out_too():
    from routers.export import _build_observation_rows

    def image(uuid, *detections):
        return SimpleNamespace(
            uuid=uuid, filename=f"{uuid}.jpg", captured_at=datetime(2026, 12, 7, 10, 0),
            camera_id=1, deployment_id=None, gps_lat=None, gps_lon=None,
            is_verified=False, tags=[], detections=list(detections), human_observations=[],
        )

    headers, rows = _build_observation_rows(
        [image("mound", _box(1, "blank")), image("both", _box(2, "blank"), _box(3, "fox"))],
        {1: "CAM-1"}, {}, {}, {}, "SpeciesNet", 0.5, None, ZoneInfo("Europe/Amsterdam"),
    )
    found = [(row[headers.index("image_uuid")], row[headers.index("species")], row[headers.index("count")]) for row in rows]
    assert found == [("mound", "blank", ""), ("both", "fox", 1)]
