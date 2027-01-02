"""The specs of the demo projects (scripts/demo_projects.py).

A spec is data that nothing checks until the nightly reset of the demo server
runs it. A label the model does not know, or a species without a photo, would
stop that reset or show wrong names, so they are checked here.
"""
import os
import sys

import pytest

HERE = os.path.dirname(__file__)
for folder in (os.path.join(HERE, "..", "..", "scripts"), os.path.join(HERE, "..", "..", "services", "api")):
    if folder not in sys.path:
        sys.path.insert(0, folder)

from demo_projects import DEMO_PROJECTS, EMPTY_SCENE  # noqa: E402
from shared.classification_models import (  # noqa: E402
    CLASSIFICATION_MODELS, SPECIESNET, class_labels, speciesnet_taxa,
)
from shared.taxonomy import normalize_taxon  # noqa: E402
from routers.service import VALID_ACTION_TYPES  # noqa: E402

projects = pytest.mark.parametrize("p", DEMO_PROJECTS, ids=lambda p: p.key)


def test_the_projects_differ():
    assert len({p.key for p in DEMO_PROJECTS}) == len(DEMO_PROJECTS)
    assert len({p.name for p in DEMO_PROJECTS}) == len(DEMO_PROJECTS)
    assert len({p.model for p in DEMO_PROJECTS}) == len(DEMO_PROJECTS)


@projects
def test_every_label_is_one_the_model_gives(p):
    """A visitor's upload gets its label from the model. The seeded photos
    must carry the same names, or the project shows two kinds."""
    model = CLASSIFICATION_MODELS[p.model]
    if model.kind == SPECIESNET:
        assert {normalize_taxon(latin) for latin in p.taxonomy} <= speciesnet_taxa()
        assert set(p.species) <= set(p.taxonomy.values())
    else:
        assert p.taxonomy is None
        assert set(p.species) <= set(p.included_species) <= set(class_labels(p.model))


@projects
def test_every_species_has_photos_with_a_box(p):
    assert set(p.photos) == set(p.species) | {EMPTY_SCENE}
    for label, cfg in p.species.items():
        numbers = [len(photo["boxes"]) for photo in p.photos[label]]
        assert 1 in numbers, f"{label} needs a photo of one animal"
        # A group photo only makes sense for a species that is seen together.
        assert max(numbers) == 1 or cfg.get("group"), label
        for photo in p.photos[label]:
            for x, y, width, height in photo["boxes"]:
                assert 0 <= x and 0 <= y and x + width <= 1.001 and y + height <= 1.001, (label, photo)
    assert p.photos[EMPTY_SCENE]
    for photos in p.photos.values():
        assert all(photo["url"].startswith("https://") and photo["source"] for photo in photos)


@projects
def test_the_rest_of_a_spec_points_at_its_species(p):
    assert set(p.alert_species) <= set(p.species)
    for rule in p.alerts:
        assert set(rule["species"]) <= set(p.species) | {"person", "vehicle"}
        assert ("hour_from" in rule) == ("hour_to" in rule)
    assert set(p.threshold_overrides) <= set(p.species)
    assert set(p.confusion) | set(p.confusion.values()) <= set(p.species)
    assert abs(sum(cfg["weight"] for cfg in p.species.values()) - 1) < 0.01


@projects
def test_the_service_work_uses_actions_the_app_knows(p):
    assert p.visits and p.tasks
    for _, actions, note in p.visits + p.tasks:
        assert actions and set(actions) <= VALID_ACTION_TYPES, actions
        assert note


@projects
def test_there_is_a_name_for_every_site(p):
    """A camera that moved opens a second site, so a project can need more
    sites than cameras. Twice as many names is always enough."""
    assert len(set(p.site_names)) == len(p.site_names)
    assert len(p.site_names) >= 2 * p.cameras
    assert p.cameras >= 8, "the showcase fields need a handful of cameras"
