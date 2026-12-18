"""One rule in three forms: which AI species answers are shown and counted
(shared/classification_visibility.py)."""
import pytest
from sqlalchemy.dialects import postgresql

from shared.classification_visibility import (
    is_visible_classification,
    visible_classification,
    visible_classification_sql,
)
from shared.nothing_here import NOTHING_HERE_LABELS

THRESHOLDS = {"default": 0.3, "overrides": {"bird": 0.8}}


@pytest.mark.parametrize("species, confidence, shown", [
    ("fox", 0.3, True),
    ("fox", 0.29, False),
    ("bird", 0.79, False),
    ("bird", 0.8, True),
])
def test_the_threshold_of_the_species(species, confidence, shown):
    assert is_visible_classification(THRESHOLDS, species, confidence) is shown


def test_no_thresholds_show_every_species():
    assert is_visible_classification(None, "fox", 0.01)


@pytest.mark.parametrize("label", sorted(NOTHING_HERE_LABELS))
def test_a_box_without_an_animal_never_shows(label):
    # Not at the highest score, and not with a threshold of zero for it.
    assert not is_visible_classification(None, label, 1.0)
    assert not is_visible_classification({"default": 0.0, "overrides": {label: 0.0}}, label, 1.0)


@pytest.mark.parametrize("label", sorted(NOTHING_HERE_LABELS))
def test_both_sql_forms_carry_the_same_list(label):
    clause = str(visible_classification().compile(
        dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True},
    ))
    assert f"'{label}'" in clause and "NOT IN" in clause
    assert f"'{label}'" in visible_classification_sql() and "NOT IN" in visible_classification_sql()


def test_the_raw_sql_reads_the_thresholds_of_the_alias_it_is_given():
    assert "p.classification_thresholds" in visible_classification_sql()
    assert "s.classification_thresholds" in visible_classification_sql("s")
    assert "p.classification_thresholds" not in visible_classification_sql("s")
