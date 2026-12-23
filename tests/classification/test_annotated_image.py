"""Tests for classification annotated_image helper functions."""
from annotated_image import (
    hex_to_rgb,
    _label_texts,
    _percent,
    Detection,
    Classification,
    get_category_color,
)
from shared.colors import ALERT, BOX_COLORS


class TestHexToRgb:
    def test_black(self):
        assert hex_to_rgb("#000000") == (0, 0, 0)

    def test_white(self):
        assert hex_to_rgb("#ffffff") == (255, 255, 255)

    def test_animal_color(self):
        assert hex_to_rgb("#a0b7e8") == (160, 183, 232)

    def test_without_hash(self):
        assert hex_to_rgb("ff8945") == (255, 137, 69)


class TestGetCategoryColor:
    def test_every_category_has_its_own_color(self):
        colors = [get_category_color(c) for c in ("animal", "person", "vehicle")]
        assert colors == [BOX_COLORS["animal"], BOX_COLORS["person"], BOX_COLORS["vehicle"]]
        assert len(set(colors)) == 3

    def test_unknown_returns_the_alert_color(self):
        assert get_category_color("spaceship") == ALERT


BOX = {"x": 0, "y": 0, "width": 10, "height": 10}


class TestPercent:
    def test_rounds_up_like_the_frontend(self):
        assert _percent(0.896) == 90

    def test_half_rounds_up_not_to_even(self):
        assert _percent(0.125) == 13

    def test_bounds(self):
        assert _percent(0.0) == 0
        assert _percent(1.0) == 100


class TestLabelTexts:
    def test_animal_uses_detection_then_species_confidence(self):
        det = Detection(bbox=BOX, category="animal", confidence=0.92)
        cls = Classification(species="red_fox", confidence=0.45)
        assert _label_texts(det, cls, {}) == ("Animal 92%", "Red fox 45%")

    def test_person_has_no_species_line(self):
        det = Detection(bbox=BOX, category="person", confidence=0.81)
        cls = Classification(species="person", confidence=0.81)
        assert _label_texts(det, cls, {}) == ("Person 81%", None)

    def test_both_lines_follow_the_projects_language(self):
        names = {"animal": "Animal", "person": "Personne", "red_fox": "Renard"}
        det = Detection(bbox=BOX, category="animal", confidence=0.92)
        cls = Classification(species="red_fox", confidence=0.45)
        assert _label_texts(det, cls, names) == ("Animal 92%", "Renard 45%")
        person = Detection(bbox=BOX, category="person", confidence=0.81)
        assert _label_texts(person, Classification(species="person", confidence=0.81), names) == ("Personne 81%", None)
