"""The Camtrap DP observations.csv: every row fills every column."""
import csv
import io
import os
import sys
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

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


def _rows() -> dict:
    """One row of each kind (human, AI, blank), by observationID."""
    from routers.export import _build_observations_csv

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
    content, _species = _build_observations_csv(
        [
            _entry("img-human", True, human_observations=[human]),
            _entry("img-ai", False, detections=[detection]),
            _entry("img-blank", False),
        ],
        taxonomy_lookup={},
        classifier="DeepFaune",
        detection_threshold=0.5,
        classification_thresholds=None,
        tz=ZoneInfo("Europe/Amsterdam"),
    )
    return {row["observationID"]: row for row in csv.DictReader(io.StringIO(content), strict=True)}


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
