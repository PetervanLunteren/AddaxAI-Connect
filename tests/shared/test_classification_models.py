"""The classification model catalog and its helpers."""
import csv
import io

import pytest

from shared.classification_models import (
    CLASSIFICATION_MODELS,
    DEEPFAUNE_ID,
    FIXED,
    MEMORY_MARGIN_MB,
    MODEL_ZOO_URL,
    SPECIESNET,
    SPECIESNET_ID,
    TAXONOMY_DIR,
    ClassificationModel,
    class_labels,
    fits_in_memory,
    get_model,
    normalise_label,
    speciesnet_taxa,
    taxon_names,
    taxonomy,
    taxonomy_rows,
)
from shared.label_names import LANGUAGES

# The 38 labels DeepFaune stored before models were picked per project.
# Every existing classification, rule and species filter uses these, so the
# catalog's DeepFaune labels must stay exactly this set.
OLD_DEEPFAUNE_CLASSES = [
    "bison", "badger", "ibex", "beaver", "red_deer", "golden_jackal", "chamois",
    "cat", "goat", "roe_deer", "dog", "raccoon_dog", "fallow_deer", "squirrel",
    "moose", "equid", "genet", "wolverine", "hedgehog", "lagomorph", "wolf",
    "otter", "lynx", "marmot", "micromammal", "mouflon", "sheep", "mustelid",
    "bird", "bear", "porcupine", "nutria", "muskrat", "raccoon", "fox",
    "reindeer", "wild_boar", "cow",
]


class TestCatalog:
    def test_every_entry_is_complete(self):
        for model in CLASSIFICATION_MODELS.values():
            assert model.kind in (FIXED, SPECIESNET), model.id
            assert len(model.revision) == 40, model.id
            assert model.memory_mb > 0, model.id
            assert model.weights_file and model.name and model.developer, model.id
            assert model.licence_url.startswith("https://"), model.id
            assert model.region in ("global", "europe", "africa", "americas", "asia", "oceania"), model.id

    def test_every_fixed_model_has_its_taxonomy_csv(self):
        for model in CLASSIFICATION_MODELS.values():
            if model.kind == FIXED:
                assert (TAXONOMY_DIR / f"{model.id}.csv").exists(), model.id
                assert class_labels(model.id), model.id

    def test_every_taxonomy_csv_is_safe_for_every_reader(self):
        # The same file is read by AddaxAI desktop, by column name but with
        # no room for a short row, a byte order mark or a first column that
        # is not model_class (see "Species names" in DEVELOPERS.md).
        for model in CLASSIFICATION_MODELS.values():
            if model.kind != FIXED:
                continue
            raw = (TAXONOMY_DIR / f"{model.id}.csv").read_bytes()
            assert not raw.startswith(b"\xef\xbb\xbf"), model.id
            rows = list(csv.reader(io.StringIO(raw.decode("utf-8"), newline="")))
            assert rows[0][0] == "model_class", model.id
            assert all(len(row) == len(rows[0]) for row in rows), model.id

    def test_a_language_column_is_complete_or_absent(self):
        # A half-filled column would never be offered, so it is a mistake.
        for model in CLASSIFICATION_MODELS.values():
            if model.kind != FIXED:
                continue
            rows = taxonomy_rows(model.id)
            for column in rows[0]:
                if column.startswith("common_name_"):
                    assert column.removeprefix("common_name_") in LANGUAGES, (model.id, column)
                    assert all(row[column].strip() for row in rows), (model.id, column)

    def test_info_url_is_the_zoo_entry_except_for_speciesnet(self):
        assert get_model(DEEPFAUNE_ID).info_url == f"{MODEL_ZOO_URL}#{DEEPFAUNE_ID}"
        assert get_model(SPECIESNET_ID).info_url.startswith("https://github.com/google/")

    def test_the_credited_owner_falls_back_to_the_developer(self):
        assert get_model(DEEPFAUNE_ID).credited_owner == "The DeepFaune initiative"
        assert get_model("KIR-HEX-v1").credited_owner == "OSI-Panthera"
        assert get_model("KIR-HEX-v1").developer == "Hex Data"
        for model in CLASSIFICATION_MODELS.values():
            assert model.owner is None or model.owner.strip(), model.id

    def test_hf_repo(self):
        assert get_model(DEEPFAUNE_ID).hf_repo == "Addax-Data-Science/EUR-DF-v1-4"

    def test_unknown_id(self):
        with pytest.raises(KeyError):
            get_model("nope")


class TestLabels:
    def test_normalise(self):
        assert normalise_label("Red deer") == "red_deer"
        assert normalise_label(" wild boar ") == "wild_boar"
        assert normalise_label("black-headed goanna sp") == "black-headed_goanna_sp"

    def test_deepfaune_labels_are_the_old_ones(self):
        assert class_labels(DEEPFAUNE_ID) == sorted(OLD_DEEPFAUNE_CLASSES)

    def test_labels_are_unique_per_model(self):
        for model in CLASSIFICATION_MODELS.values():
            labels = class_labels(model.id)
            assert len(labels) == len(set(labels)), model.id

    def test_speciesnet_has_no_fixed_labels(self):
        assert class_labels(SPECIESNET_ID) == []
        assert taxonomy(SPECIESNET_ID) == {}


class TestTaxonomy:
    def test_species_genus_and_class_rows(self):
        deepfaune = taxonomy(DEEPFAUNE_ID)
        assert deepfaune["fox"] == {"scientific_name": "Vulpes vulpes", "taxon_rank": "species", "taxon_id": "col:5BSG3"}
        assert deepfaune["dog"] == {"scientific_name": "Canis lupus familiaris", "taxon_rank": "species", "taxon_id": "col:5G6ZJ"}
        assert deepfaune["equid"] == {"scientific_name": "Equidae", "taxon_rank": "family", "taxon_id": "col:9TL"}
        assert deepfaune["lagomorph"] == {"scientific_name": "Lagomorpha", "taxon_rank": "order", "taxon_id": "col:3F2"}
        assert deepfaune["bird"] == {"scientific_name": "Aves", "taxon_rank": "class", "taxon_id": "col:V2"}

    def test_row_without_taxonomy(self):
        # "empty" and "vehicle" rows have every taxon column blank
        assert taxonomy("SWUSA-SDZWA-v3")["vehicle"] == {"scientific_name": None, "taxon_rank": None, "taxon_id": None}

    def test_every_model_file_has_taxon_ids(self):
        # A Catalogue of Life id per class, None only for a row whose name
        # found no exact match (and for rows without a taxon).
        for model in CLASSIFICATION_MODELS.values():
            if model.kind != FIXED:
                continue
            ids = [info["taxon_id"] for info in taxonomy(model.id).values()]
            assert any(ids), model.id
            assert all(taxon_id.startswith("col:") for taxon_id in ids if taxon_id), model.id


class TestFitsInMemory:
    model = ClassificationModel(
        "X", "X", "", "", "europe", "", "https://x", FIXED, "0" * 40, 1000, "x.pt",
    )

    def test_loaded_always_fits(self):
        assert fits_in_memory(self.model, 0, ["X"])

    def test_needs_its_load_peak_plus_the_margin(self):
        assert fits_in_memory(self.model, 1000 + MEMORY_MARGIN_MB, [])
        assert not fits_in_memory(self.model, 1000 + MEMORY_MARGIN_MB - 1, [])

    def test_other_loaded_models_do_not_help(self):
        assert not fits_in_memory(self.model, 100, ["Y"])


class TestSpeciesNetTaxa:
    def test_the_vendored_file_is_there(self):
        assert (TAXONOMY_DIR / f"{SPECIESNET_ID}.txt").exists()

    def test_every_rank_is_a_name(self):
        taxa = speciesnet_taxa()
        for name in ("mammalia", "carnivora", "canidae", "canis", "canis lupus", "canis familiaris"):
            assert name in taxa, name

    def test_a_trinomial_is_a_name(self):
        assert "sus scrofa scrofa" in speciesnet_taxa()

    def test_the_even_toed_order_has_one_name(self):
        taxa = speciesnet_taxa()
        assert "artiodactyla" in taxa
        assert "cetartiodactyla" not in taxa

    def test_lines_without_a_taxon_give_no_name(self):
        taxa = speciesnet_taxa()
        for name in ("", "blank", "animal", "vehicle", "no cv result"):
            assert name not in taxa, name

    def test_names_from_rows(self):
        rows = [("mammalia", "Cetartiodactyla", "cervidae", "", ""), ("aves", "", "", "", "")]
        assert taxon_names(rows) == {"mammalia", "artiodactyla", "cervidae", "aves"}
