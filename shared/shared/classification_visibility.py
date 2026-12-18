"""
Which AI species answers are shown and counted.

Lives in `shared/` so the API and the notifications service ask the same
question in the same way. An animal box shows its species when both hold:

1. The label is a species. A label that means "there is no animal in this
   box" (shared.nothing_here) never shows, whatever its score.
2. The classification confidence is at or above the project's threshold for
   that species.

The Project.classification_thresholds JSON has shape:
    {"default": 0.0, "overrides": {"red_fox": 0.7, ...}}

The effective threshold for a given (project, species) is:
    COALESCE(overrides[species], default, 0.0)

One rule in three forms: a SQLAlchemy clause, a raw SQL text and a Python
function. tests/api/test_classification_visibility.py holds them together.
"""
from typing import Any, Dict, Optional

from sqlalchemy import Float, and_, cast, func

from .models import Classification, Project
from .nothing_here import NOTHING_HERE_LABELS, is_nothing_here


def visible_classification():
    """
    SQLAlchemy boolean expression: True for a classification that shows.
    Use inside a `.where(...)` of any query that already joins
    Classification and Project.

    Uses the `->` and `->>` operators directly via SQLAlchemy's `.op()`
    so the same expression works against either `json` or `jsonb` columns
    (the model uses the generic `JSON` type which is plain `json` on
    PostgreSQL; `astext` would require `jsonb`).
    """
    overrides_value = cast(
        Project.classification_thresholds.op("->")("overrides").op("->>")(
            Classification.species
        ),
        Float,
    )
    default_value = cast(
        Project.classification_thresholds.op("->>")("default"),
        Float,
    )
    effective = func.coalesce(overrides_value, default_value, 0.0)
    return and_(
        Classification.species.notin_(sorted(NOTHING_HERE_LABELS)),
        Classification.confidence >= effective,
    )


def visible_classification_sql(project: str = "p") -> str:
    """The same rule as raw SQL, for text() queries. The surrounding query
    aliases `classifications` as `cl`; `project` is the alias of the row
    that carries classification_thresholds."""
    labels = ", ".join(f"'{label}'" for label in sorted(NOTHING_HERE_LABELS))
    return f"""(
        cl.species NOT IN ({labels})
        AND cl.confidence >= COALESCE(
            ({project}.classification_thresholds->'overrides'->>cl.species)::float,
            ({project}.classification_thresholds->>'default')::float,
            0.0
        )
    )"""


def effective_classification_threshold(
    thresholds: Optional[Dict[str, Any]], species: str,
) -> float:
    """
    Resolve the effective per-species threshold from a project's
    classification_thresholds dict. Mirrors the SQL COALESCE expression
    above.

    Returns 0.0 (no filtering) when the project has no thresholds set.
    """
    if not thresholds:
        return 0.0
    overrides = thresholds.get("overrides") or {}
    if species in overrides:
        return float(overrides[species])
    default = thresholds.get("default")
    return float(default) if default is not None else 0.0


def is_visible_classification(
    thresholds: Optional[Dict[str, Any]], species: str, confidence: float,
) -> bool:
    """The same rule for one classification already in memory."""
    return (
        not is_nothing_here(species)
        and confidence >= effective_classification_threshold(thresholds, species)
    )
