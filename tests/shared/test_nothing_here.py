"""The labels that mean "there is no animal in this box" (shared/nothing_here.py)."""
import pytest

from shared.classification_models import (
    FIXED, _MODELS, class_labels, species_labels,
)
from shared.nothing_here import NOTHING_HERE_LABELS, is_nothing_here
from shared.taxonomy import BLANK

FIXED_MODELS = [model.id for model in _MODELS if model.kind == FIXED]

# What each model calls a box without an animal. A model that is not here
# has no such class. When a new model fails this test, read its class list:
# a new word for "nothing here" goes into NOTHING_HERE_LABELS.
EXPECTED = {
    "ANT-ADS-v1": {"false_detection"},
    "ARC-ADS-v1": {"false_detection"},
    "HWI-ADS-v1": {"false_detection"},
    "IND-ADS-v1": {"false_detection"},
    "KIR-HEX-v1": {"vide"},
    "NZI-ADS-v2": {"false_detection"},
    "PAN-SDZWA-v1": {"empty"},
    "SBUSA-ADS-v1": {"false_detection"},
    "SWUSA-SDZWA-v3": {"empty"},
    "VIC-ADS-v1": {"false_detection"},
}


def test_a_label_is_on_the_list_or_not():
    assert is_nothing_here("blank") and is_nothing_here("false_detection")
    assert not is_nothing_here("fox") and not is_nothing_here("unknown animal")
    # Stored labels are lowercase with underscores, and so is the list.
    assert not is_nothing_here("False detection")


def test_speciesnets_word_is_on_the_list():
    assert BLANK in NOTHING_HERE_LABELS


@pytest.mark.parametrize("model_id", FIXED_MODELS)
def test_the_nothing_here_classes_of_every_model(model_id):
    found = {label for label in class_labels(model_id) if is_nothing_here(label)}
    assert found == EXPECTED.get(model_id, set())


def test_every_word_on_the_list_is_in_use():
    in_models = set().union(*EXPECTED.values())
    assert NOTHING_HERE_LABELS == in_models | {BLANK}


@pytest.mark.parametrize("model_id", FIXED_MODELS)
def test_the_labels_a_person_can_pick_leave_them_out(model_id):
    assert set(class_labels(model_id)) - set(species_labels(model_id)) == EXPECTED.get(model_id, set())
