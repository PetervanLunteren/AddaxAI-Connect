"""The name a label is shown with, per model and language."""
from shared.classification_models import (
    CLASSIFICATION_MODELS,
    DEEPFAUNE_ID,
    FIXED,
    SPECIESNET_ID,
    class_labels,
)
from shared.label_names import (
    FIXED_LABEL_NAMES,
    LANGUAGES,
    ORIGINAL,
    display_name,
    format_label,
    label_names,
    languages,
    name_order,
)
from shared.taxonomy import UNKNOWN_ANIMAL

# Every label that is in no model file.
FIXED_LABELS = {"person", "vehicle", "animal", "empty", "blank", UNKNOWN_ANIMAL}


class TestFormatLabel:
    def test_underscores_and_first_capital(self):
        assert format_label("red_deer") == "Red deer"
        assert format_label("wolf") == "Wolf"

    def test_the_rest_is_kept(self):
        # A SpeciesNet project writes its labels as it wants them.
        assert format_label("Red Fox") == "Red Fox"
        assert format_label("écureuil") == "Écureuil"

    def test_empty(self):
        assert format_label("") == ""


class TestLanguages:
    def test_deepfaune_has_french_and_dutch(self):
        assert languages(DEEPFAUNE_ID) == ("fr", "nl")

    def test_a_model_without_columns_has_none(self):
        assert languages("SWUSA-SDZWA-v3") == ()

    def test_speciesnet_has_none(self):
        assert languages(SPECIESNET_ID) == ()

    def test_every_language_has_every_fixed_label(self):
        # English is the language the fixed labels are written in.
        for language in LANGUAGES:
            if language == "en":
                continue
            assert set(FIXED_LABEL_NAMES[language]) == FIXED_LABELS, language

    def test_original_is_not_a_language(self):
        assert ORIGINAL not in LANGUAGES


class TestLabelNames:
    def test_a_name_for_every_class_and_fixed_label(self):
        names = label_names(DEEPFAUNE_ID, "fr")
        assert set(names) == set(class_labels(DEEPFAUNE_ID)) | FIXED_LABELS
        assert names["red_deer"] == "Cerf"
        assert names["person"] == "Personne"

    def test_original_has_no_names(self):
        assert label_names(DEEPFAUNE_ID, ORIGINAL) == {}

    def test_a_language_the_model_lacks_has_no_names(self):
        assert label_names("SWUSA-SDZWA-v3", "fr") == {}
        assert label_names(SPECIESNET_ID, "fr") == {}

    def test_every_offered_language_names_every_class(self):
        for model in CLASSIFICATION_MODELS.values():
            if model.kind != FIXED:
                continue
            for language in languages(model.id):
                names = label_names(model.id, language)
                assert all(names[label] for label in class_labels(model.id)), (model.id, language)


class TestDisplayName:
    def test_the_name_of_the_language(self):
        names = label_names(DEEPFAUNE_ID, "nl")
        assert display_name("red_deer", names) == "Edelhert"
        assert display_name(UNKNOWN_ANIMAL, names) == "Onbekend dier"

    def test_without_names_the_label_itself(self):
        assert display_name("red_deer", {}) == "Red deer"

    def test_a_label_the_names_do_not_know(self):
        # A label a person typed, or one of an older species list.
        assert display_name("pine_marten", label_names(DEEPFAUNE_ID, "fr")) == "Pine marten"

    def test_the_lookup_ignores_case(self):
        # The spatial export pools its species in lowercase, a verified
        # label can carry capitals.
        assert display_name("Red_Deer", label_names(DEEPFAUNE_ID, "fr")) == "Cerf"


class TestNameOrder:
    def test_accents_and_case_do_not_count(self):
        names = ["Vache", "Écureuil", "chat", "Équidé", "Daim"]
        assert sorted(names, key=name_order) == ["chat", "Daim", "Écureuil", "Équidé", "Vache"]

    def test_a_french_list_reads_alphabetically(self):
        names = label_names(DEEPFAUNE_ID, "fr")
        shown = sorted((names[label] for label in class_labels(DEEPFAUNE_ID)), key=name_order)
        assert shown.index("Écureuil") < shown.index("Loup") < shown.index("Vache")
