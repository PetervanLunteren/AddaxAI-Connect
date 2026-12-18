"""Which events and which photo a live image gives.

These run the real send_live_alerts, with stand-ins for the database, the
storage and the queue only. An earlier version tested copies of the code, and
a person next to a weak animal box went without an alert unnoticed.
"""
from contextlib import contextmanager
from io import BytesIO
from types import SimpleNamespace

import pytest
from PIL import Image, ImageChops

import live_alerts
from records import Classification, DetectionInfo

WIDTH, HEIGHT = 400, 300
LEFT = [0.1, 0.1, 0.3, 0.5]
RIGHT = [0.6, 0.1, 0.3, 0.5]


def _noise_photo() -> bytes:
    """Noise, so a blur is easy to see."""
    buffer = BytesIO()
    Image.effect_noise((WIDTH, HEIGHT), 80).convert("RGB").save(buffer, "JPEG", quality=95)
    return buffer.getvalue()


PHOTO = _noise_photo()


def _box(detection_id, category, confidence, bbox=LEFT):
    return DetectionInfo(detection_id, category, confidence, bbox, WIDTH, HEIGHT)


@pytest.fixture
def alerts(monkeypatch):
    """send(detections, classifications) gives the published events. What the
    drawing got is in alerts.drawn, the photo it drew on in alerts.photo."""
    project = SimpleNamespace(
        id=1, detection_threshold=0.5, classification_model="EUR-DF-v1-4", label_language="en",
        blur_categories=lambda: ["person", "vehicle"],
    )
    rows = {
        "Image": SimpleNamespace(
            uuid="img-1", camera_id=3, storage_path="cam/img-1.jpg", gps_lat=52.1, gps_lon=5.2,
            image_metadata={"DateTimeOriginal": "2026:12:01 10:00:00"},
        ),
        "Camera": SimpleNamespace(id=3, project_id=1, device_id="CAM-3"),
        "Project": project,
    }
    state = SimpleNamespace(project=project, rows=rows, drawn=None, photo=None, events=[])

    @contextmanager
    def session():
        yield SimpleNamespace(query=lambda model: SimpleNamespace(
            filter=lambda *_: SimpleNamespace(first=lambda: rows[model.__name__])
        ))

    def draw(image_path, detections, names):
        state.photo = Image.open(image_path).convert("RGB")
        state.drawn = [(d.category, c.species, d.bbox) for d, c in detections]
        return b"drawn"

    def send(detections, classifications=()):
        state.events.clear()
        live_alerts.send_live_alerts("img-1", detections, list(classifications), "queue time")
        return state.events

    monkeypatch.setattr(live_alerts, "get_db_session", session)
    monkeypatch.setattr(live_alerts, "StorageClient", lambda: SimpleNamespace(
        download_fileobj=lambda bucket, path: PHOTO
    ))
    monkeypatch.setattr(live_alerts, "generate_annotated_image", draw)
    monkeypatch.setattr(
        live_alerts, "upload_annotated_image_to_minio",
        lambda image_bytes, image_uuid: f"annotated/{image_uuid}.jpg",
    )
    monkeypatch.setattr(
        live_alerts, "RedisQueue", lambda name: SimpleNamespace(publish=state.events.append)
    )
    state.send = send
    return state


def _species(events):
    return [event["species"] for event in events]


# --- Which events -----------------------------------------------------------

@pytest.mark.parametrize("category", ["person", "vehicle"])
def test_a_weak_animal_box_does_not_silence_a_person_or_vehicle(alerts, category):
    events = alerts.send(
        [_box(1, category, 0.93), _box(2, "animal", 0.20, RIGHT)],
        [Classification(2, "roe_deer", 0.9)],
    )
    assert _species(events) == [category]
    assert [category for category, *_ in alerts.drawn] == [category]


def test_a_photo_without_animals_alerts(alerts):
    events = alerts.send([_box(1, "vehicle", 0.8), _box(2, "person", 0.93, RIGHT)])
    assert _species(events) == ["person", "vehicle"]


def test_an_animal_and_a_person_both_alert(alerts):
    events = alerts.send(
        [_box(1, "person", 0.93), _box(2, "animal", 0.81, RIGHT)],
        [Classification(2, "roe_deer", 0.9)],
    )
    assert _species(events) == ["roe_deer", "person"]


def test_a_weak_person_does_not_alert_next_to_an_animal(alerts):
    events = alerts.send(
        [_box(1, "person", 0.2), _box(2, "animal", 0.81, RIGHT)],
        [Classification(2, "roe_deer", 0.9)],
    )
    assert _species(events) == ["roe_deer"]
    assert [category for category, *_ in alerts.drawn] == ["animal"]


@pytest.mark.parametrize("label", ["blank", "false_detection", "empty", "vide"])
def test_a_box_without_an_animal_gives_no_event_and_no_photo(alerts, label):
    events = alerts.send([_box(1, "animal", 0.9)], [Classification(1, label, 0.97)])
    assert events == []
    assert alerts.photo is None


def test_a_box_without_an_animal_is_not_drawn_next_to_a_real_one(alerts):
    events = alerts.send(
        [_box(1, "animal", 0.9), _box(2, "animal", 0.8, RIGHT)],
        [Classification(1, "blank", 0.97), Classification(2, "roe_deer", 0.9)],
    )
    assert _species(events) == ["roe_deer"]
    assert [species for _category, species, _bbox in alerts.drawn] == ["roe_deer"]


def test_only_weak_boxes_give_no_event_and_no_photo(alerts):
    events = alerts.send(
        [_box(1, "person", 0.49), _box(2, "animal", 0.2)], [Classification(2, "fox", 0.9)]
    )
    assert events == []
    assert alerts.photo is None


def test_a_box_on_the_threshold_counts(alerts):
    assert _species(alerts.send([_box(1, "animal", 0.5)], [Classification(1, "fox", 0.9)])) == ["fox"]
    assert _species(alerts.send([_box(1, "person", 0.5)])) == ["person"]


# --- What an event holds ----------------------------------------------------

def test_one_event_per_species_from_its_best_box(alerts):
    events = alerts.send(
        [_box(1, "animal", 0.92), _box(2, "animal", 0.80), _box(3, "animal", 0.3)],
        [Classification(1, "fox", 0.70), Classification(2, "fox", 0.95), Classification(3, "fox", 0.99)],
    )
    assert events == [{
        "event_type": "species_detection",
        "project_id": 1,
        "image_uuid": "img-1",
        "camera_id": 3,
        "camera_name": "CAM-3",
        "camera_location": {"lat": 52.1, "lon": 5.2},
        "species": "fox",
        "confidence": 0.95,
        "detection_confidence": 0.80,
        "detection_count": 3,
        "species_count": 2,
        "annotated_minio_path": "annotated/img-1.jpg",
        "timestamp": "2026:12:01 10:00:00",
    }]


def test_a_person_event_holds_the_same_fields(alerts):
    animal, = alerts.send([_box(1, "animal", 0.9)], [Classification(1, "fox", 0.9)])
    person, = alerts.send([_box(1, "person", 0.7), _box(2, "person", 0.9, RIGHT)])
    assert person.keys() == animal.keys()
    assert (person["confidence"], person["detection_confidence"]) == (0.9, 0.9)
    assert (person["detection_count"], person["species_count"]) == (2, 2)
    assert person["annotated_minio_path"] == "annotated/img-1.jpg"


def test_a_photo_without_gps_or_time_sends_no_place_and_the_queue_time(alerts):
    alerts.rows["Image"].gps_lat = None
    alerts.rows["Image"].image_metadata = None
    event, = alerts.send([_box(1, "person", 0.9)])
    assert (event["camera_location"], event["timestamp"]) == (None, "queue time")


# --- The photo --------------------------------------------------------------

def _changed(alerts, bbox) -> float:
    """How much the photo differs from the original inside a box, 0 to 255."""
    area = (int(bbox[0] * WIDTH), int(bbox[1] * HEIGHT),
            int((bbox[0] + bbox[2]) * WIDTH), int((bbox[1] + bbox[3]) * HEIGHT))
    original = Image.open(BytesIO(PHOTO)).convert("RGB")
    difference = ImageChops.difference(original, alerts.photo).crop(area).convert("L")
    values = difference.histogram()
    return sum(level * count for level, count in enumerate(values)) / sum(values)


def test_a_person_is_blurred_and_an_animal_is_not(alerts):
    alerts.send(
        [_box(1, "person", 0.93, LEFT), _box(2, "animal", 0.81, RIGHT)],
        [Classification(2, "roe_deer", 0.9)],
    )
    assert _changed(alerts, LEFT) > 20
    assert _changed(alerts, RIGHT) < 10


def test_only_the_categories_the_project_blurs_are_blurred(alerts):
    alerts.project.blur_categories = lambda: ["vehicle"]
    alerts.send([_box(1, "person", 0.93, LEFT), _box(2, "vehicle", 0.9, RIGHT)])
    assert _changed(alerts, LEFT) < 10
    assert _changed(alerts, RIGHT) > 20


def test_boxes_are_drawn_in_pixels(alerts):
    alerts.send([_box(1, "person", 0.93, [0.25, 0.5, 0.5, 0.25])])
    assert alerts.drawn == [("person", "person", {"x": 100, "y": 150, "width": 200, "height": 75})]


@pytest.mark.parametrize("step", [
    "StorageClient", "_blur", "generate_annotated_image", "upload_annotated_image_to_minio",
])
def test_a_failing_photo_costs_the_photo_not_the_alert(alerts, monkeypatch, step):
    def fail(*_, **__):
        raise RuntimeError("no photo")

    monkeypatch.setattr(live_alerts, step, fail)
    events = alerts.send(
        [_box(1, "person", 0.93), _box(2, "animal", 0.81, RIGHT)],
        [Classification(2, "roe_deer", 0.9)],
    )
    assert _species(events) == ["roe_deer", "person"]
    assert [event["annotated_minio_path"] for event in events] == [None, None]
