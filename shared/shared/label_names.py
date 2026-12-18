"""
The name a label is shown with.

A label has a stored form that never changes ("red_deer") and a shown form.
The shown form is the name the project's language has for it, or else the
label itself with spaces and a capital ("Red deer"). Rules, thresholds,
filters and the species column of the exports all use the stored form.

Names per language are fixed data of a model: a common_name_<language> column
in its taxonomy.csv (see shared.classification_models), one name per class. A
project picks one language, or ORIGINAL for the model's own class names. A
SpeciesNet project has no such columns, its labels are its own.

Every place that shows a label to a person goes through display_name, so the
screens, the alerts, the reports and the exports cannot drift apart. The
frontend gets the same map with the project and does the same lookup in
normalizeLabel (services/frontend/src/utils/labels.ts).
"""
import unicodedata
from functools import lru_cache

from shared.classification_models import FIXED, get_model, normalise_label, taxonomy_rows
from shared.taxonomy import UNKNOWN_ANIMAL

# A project's choice for the model's own class names, the default.
ORIGINAL = "original"

# The languages a model file can carry, as the BCP 47 tag of its column and
# the ISO 639-3 code Camtrap DP asks for. A new language is a line here, a
# line in FIXED_LABEL_NAMES and a column in a model file.
#
# The tag is the shortest ISO 639 code: two letters when there is one ("fr"),
# else the three letters of ISO 639-3 ("wbp" for Warlpiri), which is then
# also the Camtrap DP code. Never invent a code. A language without any code
# gets a private-use tag ("x-noongar").
LANGUAGES = {"en": "eng", "fr": "fra", "nl": "nld"}

# The labels that are in no model file: the detector's categories, the
# fallback label, and what the screens ("empty") and the exports ("blank")
# call a photo without detections. "blank" is also the stored label of a box
# SpeciesNet saw no animal in (shared.nothing_here), which no screen shows. English has no entry, these labels are
# English already.
FIXED_LABEL_NAMES = {
    "fr": {
        "person": "Personne",
        "vehicle": "Véhicule",
        "animal": "Animal",
        "empty": "Vide",
        "blank": "Vide",
        UNKNOWN_ANIMAL: "Animal inconnu",
    },
    "nl": {
        "person": "Persoon",
        "vehicle": "Voertuig",
        "animal": "Dier",
        "empty": "Leeg",
        "blank": "Leeg",
        UNKNOWN_ANIMAL: "Onbekend dier",
    },
}


def format_label(label: str) -> str:
    """A label as it reads without a name of its own: underscores become
    spaces and the first letter a capital. The rest is kept, a SpeciesNet
    project writes its labels as it wants them."""
    text = label.replace("_", " ")
    return text[:1].upper() + text[1:]


def _column(language: str) -> str:
    return f"common_name_{language}"


@lru_cache(maxsize=None)
def languages(model_id: str) -> tuple[str, ...]:
    """The languages a project with this model can pick: those with a name
    for every class. A column that is partly filled does not count, a list
    that is half translated looks like a bug."""
    if get_model(model_id).kind != FIXED:
        return ()
    rows = taxonomy_rows(model_id)
    return tuple(
        language for language in LANGUAGES
        if all((row.get(_column(language)) or "").strip() for row in rows)
    )


@lru_cache(maxsize=None)
def label_names(model_id: str, language: str) -> dict[str, str]:
    """{stored label: shown name} for a model and a project's language. Empty
    for ORIGINAL, and for a language the model file does not have, so those
    labels show as they are. Cached, do not change the result."""
    if language not in languages(model_id):
        return {}
    names = dict(FIXED_LABEL_NAMES.get(language, {}))
    for row in taxonomy_rows(model_id):
        names[normalise_label(row["model_class"])] = row[_column(language)].strip()
    return names


def display_name(label: str, names: dict[str, str]) -> str:
    """The name to show for a stored label, given label_names of its project."""
    return names.get(label.lower()) or format_label(label)


def name_order(name: str) -> str:
    """Sort key for shown names, so a list reads alphabetically in any
    language: case and accents do not count ("Écureuil" sorts with the E,
    not after "Vache"), like localeCompare in the browser."""
    decomposed = unicodedata.normalize("NFKD", name.casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))
