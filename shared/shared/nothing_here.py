"""
The labels that mean "there is no animal in this box".

A species model can answer that the box the detector drew holds nothing:
SpeciesNet says "blank", other models say "false detection", "empty" or
"vide". The box is stored like every other, with that label and the model's
score. The label is not a species, so such a box is not an animal: it is not
shown, not counted, not exported and never alerts, and a photo with only
such boxes is an empty photo.

One list for every model, in the stored form of the label (lowercase with
underscores). A new model with another such class adds its word here. The
rule that reads the list is in shared.classification_visibility.
"""

NOTHING_HERE_LABELS = frozenset({"blank", "empty", "false_detection", "vide"})


def is_nothing_here(label: str) -> bool:
    """True for a label that says the box holds no animal."""
    return label in NOTHING_HERE_LABELS
