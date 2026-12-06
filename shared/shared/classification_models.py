"""
The classification models a project can pick, and what Connect knows about
each without loading it.

The single source of truth for the classification worker (what to download
and how to run it), the API (the create dialog, label lists, exports, the
About page) and the notifications (scientific names, the classifier field).

Every model lives in the Addax-Data-Science HuggingFace org and is pinned to
a commit, so a push to a model repo never changes Connect's results without a
code change here. There are two kinds:

- "fixed": a model with a fixed class list, run through the model's own
  inference.py, the same contract AddaxAI desktop uses. Its taxonomy.csv is
  vendored in model_taxonomy/<id>.csv from the same commit, so the labels
  and scientific names are known without the weights. To update a model,
  change the revision and replace the CSV from that revision:
  curl -L https://huggingface.co/Addax-Data-Science/<id>/resolve/<revision>/taxonomy.csv
  The file can also hold a name per class in other languages
  (common_name_<language>, see shared.label_names) and a taxon id (taxon_id).
- "speciesnet": SpeciesNet through Google's speciesnet package, with the
  project's own label CSV (see shared.taxonomy). Its taxonomy_release.txt is
  vendored in model_taxonomy/<id>.txt from the same commit, so the API can
  refuse a CSV with a name the model does not know, and the AI taxonomist
  skill reads the same file. To update the model, change the revision and
  replace the file from that revision:
  curl -L https://huggingface.co/Addax-Data-Science/<id>/resolve/<revision>/taxonomy_release.txt

Class names are stored as labels in lowercase with underscores ("red deer"
becomes "red_deer"), one rule for every fixed model, which keeps the labels
DeepFaune stored before models were picked per project.
"""
import csv
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Iterable, Optional, Sequence

from shared.taxonomy import normalize_taxon

FIXED = "fixed"
SPECIESNET = "speciesnet"

TAXONOMY_DIR = Path(__file__).parent / "model_taxonomy"

# Free memory kept back for the rest of the server when a new model loads.
MEMORY_MARGIN_MB = 1024


@dataclass(frozen=True)
class ClassificationModel:
    id: str            # the HuggingFace repo name, also stored on the project
    name: str
    description: str   # one short line for the create dialog
    developer: str
    region: str        # europe, africa, americas, asia, oceania or global
    emoji: str
    licence_url: str
    kind: str          # FIXED or SPECIESNET
    revision: str      # pinned commit of the HuggingFace repo
    memory_mb: int     # peak worker memory while loading, measured on a CPU server
    weights_file: str  # the file inference.py loads; the backbone for SpeciesNet
    # Who the model and its data belong to, word for word from AddaxAI's
    # models.json. None when the developer owns it.
    owner: Optional[str] = None

    @property
    def credited_owner(self) -> str:
        """The owner to credit: the named owner, else the developer."""
        return self.owner or self.developer

    @property
    def hf_repo(self) -> str:
        return f"Addax-Data-Science/{self.id}"

    @property
    def info_url(self) -> str:
        """The model's page in the AddaxAI model zoo. The zoo lists SpeciesNet
        as v4.0.2 while Connect runs v4.0.1, so that one links to Google's
        repo until the two agree."""
        if self.kind == SPECIESNET:
            return "https://github.com/google/cameratrapai"
        return f"{MODEL_ZOO_URL}#{self.id}"


MODEL_ZOO_URL = "https://docs.addaxai.com/docs/reference/model-zoo"
SPECIESNET_ID = "SPECIESNET-v4-0-1-A-v1"
DEEPFAUNE_ID = "EUR-DF-v1-4"

_MODELS = [
    ClassificationModel(
        SPECIESNET_ID, "SpeciesNet v4.0.1", "Global, 2,000+ classes, labels from your own list",
        "Google", "global", "🌏",
        "https://github.com/google/cameratrapai/blob/main/LICENSE",
        SPECIESNET, "db268f48de597aa6d4d528e7e59620ab078ee65f", 400,
        "always_crop_99710272_22x8_v12_epoch_00148.pt",
    ),
    ClassificationModel(
        DEEPFAUNE_ID, "DeepFaune v1.4", "European wildlife, 38 classes",
        "The DeepFaune initiative", "europe", "🇪🇺",
        "https://creativecommons.org/licenses/by-sa/4.0/",
        FIXED, "6ee6f4979d044b07b8244d9a50bd4175cfa4575a", 2400,
        "deepfaune-vit_large_patch14_dinov2.lvd142m.v4.pt",
    ),
    ClassificationModel(
        "EUR-DF-v1-5", "DeepFaune v1.5", "European wildlife, 40 classes, adds mongoose and arctic fox",
        "The DeepFaune initiative", "europe", "🇪🇺",
        "https://creativecommons.org/licenses/by-sa/4.0/",
        FIXED, "b611e13c54858f6e54655644c03e14d797ce4bf1", 2400,
        "deepfaune-vit_large_patch16_dinov3.lvd1689m.pt",
    ),
    ClassificationModel(
        "SAH-DRY-ADS-v1", "Sub-Saharan Drylands", "East and Southern African savannas, 326 classes",
        "Addax Data Science", "africa", "🌵",
        "https://creativecommons.org/licenses/by-nc-sa/4.0/",
        FIXED, "5463803150e233fce967f0f4a6561b04e7261e44", 450,
        "sub_saharan_drylands_v1.pt",
    ),
    ClassificationModel(
        "AFR-DFV-v2", "DeepForestVision v2", "African tropical forests, 61 classes",
        "Hugo Magaldi, One Forest Vision initiative", "africa", "🌳",
        "https://creativecommons.org/licenses/by-nc-sa/4.0/",
        FIXED, "d9bb75c49f716ba3ba1fba9cf5661c7ef45ba9bd", 700,
        "DeepForestVisionV2.pth",
    ),
    ClassificationModel(
        "WUSA-SDZWA-v1", "Western USA", "Western United States, 51 classes",
        "San Diego Zoo Wildlife Alliance", "americas", "🇺🇸",
        "https://opensource.org/license/mit",
        FIXED, "6f28f67c679eaf3b8fbcb924f6a1ba4290bb2540", 450,
        "sdzwa_westernus_v1_efficientnet.pt",
    ),
    ClassificationModel(
        "SWUSA-SDZWA-v3", "Southwest USA", "Southwestern United States, 27 classes",
        "San Diego Zoo Wildlife Alliance", "americas", "🇺🇸",
        "https://opensource.org/license/mit",
        FIXED, "cdf3149ec6c73608e42fee2cb244e946d8db7d4b", 450,
        "southwest_v3.pt",
    ),
    ClassificationModel(
        "SBUSA-ADS-v1", "US Southwest borderlands", "Arizona and the Mexican border, 68 classes",
        "Addax Data Science", "americas", "🇺🇸",
        "https://www.apache.org/licenses/LICENSE-2.0",
        FIXED, "b8f90403a8b42a7ff73dca13c893b1ee7c0c1976", 550,
        "final-20260109.pt",
        owner="Tohono O'odham Nation Wildlife and Vegetation Management Program and University of Arizona School of Natural Resources and the Environment",
    ),
    ClassificationModel(
        "HWI-ADS-v1", "Hawaiʻi", "Hawaiian islands, 15 classes",
        "Addax Data Science", "americas", "🇺🇸",
        "https://creativecommons.org/licenses/by-nc/4.0/deed.en",
        FIXED, "427157560b4c51e012fa6f51e3a43b032c091452", 550,
        "final-20260317.pt",
        owner="USDA Forest Service – Pacific Southwest Research Station, Institute of Pacific Islands Forestry (IPIF) & The Nature Conservancy (TNC)",
    ),
    ClassificationModel(
        "ARC-ADS-v1", "Subarctic and low Arctic", "Northern Canada, 39 classes",
        "Addax Data Science", "americas", "🇨🇦",
        "https://creativecommons.org/licenses/by-nc/4.0/",
        FIXED, "76df3c038dce672c1836af2e1ddc48a3bd865570", 550,
        "final-20260909.pt",
        owner="Churchill Fox Project",
    ),
    ClassificationModel(
        "PAN-SDZWA-v1", "Peruvian Andes", "Andean highlands, 53 classes",
        "San Diego Zoo Wildlife Alliance", "americas", "🇵🇪",
        "https://opensource.org/license/mit",
        FIXED, "5932f99a689ed55031b18b94e311aab0019ef9f0", 450,
        "andes_v1.pt",
    ),
    ClassificationModel(
        "IND-ADS-v1", "Central India", "Central Indian forests, 40 classes",
        "Addax Data Science", "asia", "🇮🇳",
        "https://creativecommons.org/licenses/by-nc/4.0/deed.en",
        FIXED, "60cc9940f3b52de5a8f0bc5d722a60e786abf452", 550,
        "final-20260521.pt",
        owner="Wildlife Conservation Trust (WCT) - India",
    ),
    ClassificationModel(
        "KIR-HEX-v1", "Kyrgyzstan", "Central Asian mountains, 11 classes",
        "Hex Data", "asia", "🇰🇬",
        "https://creativecommons.org/licenses/by-nc-sa/4.0/",
        FIXED, "5fb5da06583ac07dc23ee91a7882fee880f9f619", 1600,
        "best_model_Fri_Sep__1_18_50_55_2023.pt",
        owner="OSI-Panthera",
    ),
    ClassificationModel(
        "GIF-JAP-v0-2", "Gifu region", "Central Japan, 13 classes, a prototype biased to deer",
        "Gifu University", "asia", "🇯🇵",
        "https://github.com/gifu-wildlife/MDetToolsForJCameraTraps?tab=MIT-1-ov-file",
        FIXED, "5da915dfe451e39730b6807403802a8169c45bd4", 400,
        "gifu-wildlife_cls_resnet50_v0.2.1.pth",
        owner="Masaki Ando",
    ),
    ClassificationModel(
        "AWC135-AWC-v1", "Australia", "All of Australia, 135 classes",
        "Australian Wildlife Conservancy", "oceania", "🇦🇺",
        "https://creativecommons.org/licenses/by-nc-sa/4.0/",
        FIXED, "a1cf611bac585569fb6f6717cd1a0e955267be41", 250,
        "awc-135-v1.pth",
    ),
    ClassificationModel(
        "VIC-ADS-v1", "Victoria", "Victoria in Australia, 212 classes",
        "Addax Data Science for Parks Victoria", "oceania", "🇦🇺",
        "https://huggingface.co/Addax-Data-Science/VIC-ADS-v1/blob/main/LICENSE.txt",
        FIXED, "270fbb1a7dff4490ca38e481988ba8b48c53fe7f", 550,
        "final-20251221.pt",
        owner="Parks Victoria",
    ),
    ClassificationModel(
        "ANT-ADS-v1", "Top End savanna", "Northern Australia, 140 classes",
        "Addax Data Science", "oceania", "🇦🇺",
        "https://creativecommons.org/licenses/by-nc/4.0/deed.en",
        FIXED, "9a10b6411deacc4ade751b56a104fd38dce7b27a", 550,
        "final-20260417.pt",
        owner="Charles Darwin University, Territory Natural Resource Management, Warddeken Land Management",
    ),
    ClassificationModel(
        "QLD-WOB-v1", "Queensland Wet Tropics", "Wet Tropics rainforest, 15 classes",
        "Prakash Palanivelu Rajmohan and Renuka Sharma", "oceania", "🇦🇺",
        "https://creativecommons.org/licenses/by/4.0/",
        FIXED, "bef3d834f70b80b4762d4409fafa9f3876234ae8", 350,
        "wildobs_QLD_WetTropics.pt",
        owner="WildObs Australia",
    ),
    ClassificationModel(
        "NZI-ADS-v2", "New Zealand invasives", "New Zealand invasive species, 24 classes",
        "Addax Data Science", "oceania", "🇳🇿",
        "https://creativecommons.org/licenses/by-nc-sa/4.0/",
        FIXED, "5bc26fb9354702b76bec668718ad36cf24c5a4b0", 550,
        "final-20260606.pt",
        owner="New Zealand Department of Conservation",
    ),
]

CLASSIFICATION_MODELS: dict[str, ClassificationModel] = {m.id: m for m in _MODELS}

# Rank names in the taxonomy.csv column order, most specific last.
_RANKS = ("class", "order", "family", "genus", "species")


def get_model(model_id: str) -> ClassificationModel:
    """The catalog entry. KeyError for an id that is not in the catalog."""
    return CLASSIFICATION_MODELS[model_id]


def normalise_label(name: str) -> str:
    """A class name as Connect stores it: lowercase, spaces to underscores."""
    return name.strip().lower().replace(" ", "_")


@lru_cache(maxsize=None)
def taxonomy_rows(model_id: str) -> tuple[dict, ...]:
    with open(TAXONOMY_DIR / f"{model_id}.csv", newline="", encoding="utf-8") as f:
        return tuple(csv.DictReader(f))


def class_labels(model_id: str) -> list[str]:
    """The labels a fixed model can produce, sorted. Empty for SpeciesNet,
    whose labels come from each project's own CSV."""
    if get_model(model_id).kind != FIXED:
        return []
    return sorted(normalise_label(row["model_class"]) for row in taxonomy_rows(model_id))


def _scientific(row: dict) -> tuple[Optional[str], Optional[str]]:
    """Scientific name and rank of one taxonomy.csv row: the binomial when
    genus and species are both filled, else the lowest filled rank,
    capitalised. (None, None) for a row with no taxonomy (empty, vehicle)."""
    genus = (row.get("genus") or "").strip()
    species = (row.get("species") or "").strip()
    if genus and species:
        return f"{genus.capitalize()} {species.lower()}", "species"
    for rank in reversed(_RANKS[:4]):
        value = (row.get(rank) or "").strip()
        if value:
            return value.capitalize(), rank
    return None, None


def taxonomy(model_id: str) -> dict[str, dict]:
    """Scientific name, rank and taxon id per label of a fixed model, as
    {label: {"scientific_name", "taxon_rank", "taxon_id"}}. The taxon id is
    the Catalogue of Life id of that scientific name ("col:T56G"), None for a
    row or a file without one. Empty for SpeciesNet."""
    if get_model(model_id).kind != FIXED:
        return {}
    result = {}
    for row in taxonomy_rows(model_id):
        name, rank = _scientific(row)
        result[normalise_label(row["model_class"])] = {
            "scientific_name": name,
            "taxon_rank": rank,
            "taxon_id": (row.get("taxon_id") or "").strip() or None,
        }
    return result


def taxon_names(taxa: Iterable[Sequence[str]]) -> frozenset[str]:
    """Every name a mapping CSV row can use, from (class, order, family,
    genus, species) rows: each filled rank, and "genus species" for a
    species. Names are written as normalize_taxon writes them."""
    names: set[str] = set()
    for taxon_class, order, family, genus, species in taxa:
        names.update(normalize_taxon(rank) for rank in (taxon_class, order, family, genus) if rank.strip())
        if genus.strip() and species.strip():
            names.add(f"{normalize_taxon(genus)} {species.strip().lower()}")
    return frozenset(names)


@lru_cache(maxsize=None)
def speciesnet_taxa() -> frozenset[str]:
    """The names SpeciesNet knows, from its vendored taxonomy_release.txt
    (lines of guid;class;order;family;genus;species;common name). The lines
    without a taxon (blank, vehicle, animal, "no cv result") give no name."""
    taxa = []
    with open(TAXONOMY_DIR / f"{SPECIESNET_ID}.txt", encoding="utf-8") as f:
        for line in f:
            parts = line.rstrip("\n").split(";")
            if len(parts) == 7 and parts[1] != "no cv result":
                taxa.append(parts[1:6])
    return taxon_names(taxa)


def fits_in_memory(model: ClassificationModel, available_mb: int, loaded: Iterable[str]) -> bool:
    """Whether the classification worker can load this model without
    running the server out of memory.

    A loaded model always fits. A new one needs its measured load peak in
    free memory, plus a margin for the rest of the server. The peak is what
    the load costs on top of a running worker, measured per model on a CPU
    server and rounded up; it is roughly twice the weight files for most
    models, and three times for the TorchScript one (KIR-HEX-v1).
    """
    if model.id in loaded:
        return True
    return model.memory_mb <= available_mb - MEMORY_MARGIN_MB
