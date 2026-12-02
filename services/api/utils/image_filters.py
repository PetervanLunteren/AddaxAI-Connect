"""
The filters the Images page and Curation share.

Each function turns one filter of a photo list into SQLAlchemy clauses.
Both lists call them, so a filter means the same on both pages. Curation
decides what a "select all matching" delete removes, and it must remove
what the Images page shows for the same filter.

The label and confidence clauses read the project's thresholds from the
outer query, which therefore joins Camera and Project.
"""
from datetime import datetime, timedelta
from typing import List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import and_, cast, or_, select
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TEXT

from shared.classification_threshold import classification_passes_threshold
from shared.models import Camera, Classification, Deployment, Detection, HumanObservation, Image, Project, Site
from utils.detection_filtering import has_visible_animal, has_visible_person_or_vehicle

# The label that asks for photos on which nothing is visible.
EMPTY = "empty"


def _parsed(value: str, name: str) -> datetime:
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid {name} format. Use ISO format (YYYY-MM-DD)",
        )


def date_range_clauses(start_date: Optional[str], end_date: Optional[str]) -> list:
    """Photos captured from start_date up to and including end_date.

    A date-only end ("2026-01-24") covers that whole day. fromisoformat
    reads it as midnight, so without the extra day a photo of 14:28 on the
    24th would fall out. An end with a time is taken literally.
    """
    clauses = []
    if start_date:
        clauses.append(Image.captured_at >= _parsed(start_date, "start_date"))
    if end_date:
        end = _parsed(end_date, "end_date")
        if len(end_date) == 10:
            clauses.append(Image.captured_at < end + timedelta(days=1))
        else:
            clauses.append(Image.captured_at <= end)
    return clauses


def flag_clauses(
    *,
    verified: Optional[str] = None,
    liked: Optional[str] = None,
    needs_review: Optional[str] = None,
    hidden: Optional[str] = None,
) -> list:
    """One clause per yes or no filter that is set to "true" or "false"."""
    clauses = []
    for column, value in (
        (Image.is_verified, verified),
        (Image.is_liked, liked),
        (Image.needs_review, needs_review),
        (Image.is_hidden, hidden),
    ):
        if value is not None and value.lower() in ("true", "false"):
            clauses.append(column == (value.lower() == "true"))
    return clauses


def site_tags_clause(tags: Optional[str]):
    """Photos at a site that carries any of the comma-separated tags, or
    None without tags. Tags describe the place, so they live on the site,
    and a photo reaches its site through its deployment."""
    tag_list = [t.strip().lower() for t in (tags or "").split(",") if t.strip()]
    if not tag_list:
        return None
    return Image.deployment_id.in_(
        select(Deployment.id)
        .join(Site, Deployment.site_id == Site.id)
        .where(
            Site.tags.isnot(None),
            cast(Site.tags, JSONB).has_any(cast(tag_list, ARRAY(TEXT))),
        )
    )


def _visible_detections():
    """Image ids of the AI boxes above the project's detection threshold."""
    return (
        select(Detection.image_id)
        .join(Image, Detection.image_id == Image.id)
        .join(Camera, Image.camera_id == Camera.id)
        .join(Project, Camera.project_id == Project.id)
        .where(Detection.confidence >= Project.detection_threshold)
    )


def _in_range(query, column, low: Optional[float], high: Optional[float]):
    if low is not None:
        query = query.where(column >= low)
    if high is not None:
        query = query.where(column <= high)
    return query


def confidence_range_clauses(
    min_detection: Optional[float],
    max_detection: Optional[float],
    min_classification: Optional[float],
    max_classification: Optional[float],
) -> list:
    """Photos with a visible AI prediction inside the confidence ranges.

    Checked photos fall out once a range is set, because the person's label
    replaces the AI confidence the range is about. A classification range
    leaves person and vehicle out, they have no classification.
    """
    detection_set = min_detection is not None or max_detection is not None
    classification_set = min_classification is not None or max_classification is not None
    if not detection_set and not classification_set:
        return []

    animals = (
        _visible_detections()
        .join(Classification, Classification.detection_id == Detection.id)
        .where(Detection.category == "animal", classification_passes_threshold())
    )
    animals = _in_range(animals, Detection.confidence, min_detection, max_detection)
    animals = _in_range(animals, Classification.confidence, min_classification, max_classification)
    if classification_set:
        return [Image.is_verified == False, Image.id.in_(animals)]

    people_and_vehicles = _in_range(
        _visible_detections().where(Detection.category.in_(["person", "vehicle"])),
        Detection.confidence, min_detection, max_detection,
    )
    return [
        Image.is_verified == False,
        or_(Image.id.in_(animals), Image.id.in_(people_and_vehicles)),
    ]


def parse_labels(species: Optional[str]) -> Tuple[List[str], bool]:
    """Split a comma-separated label filter into the names and whether
    "empty" is among them."""
    labels = [s.strip() for s in (species or "").split(",") if s.strip()]
    return [label for label in labels if label != EMPTY], EMPTY in labels


def label_clause(names: List[str], empty: bool):
    """Photos that show any of the labels, or None when no label is asked.

    A photo shows a label the way the app shows it. Checked by a person:
    what that person recorded. Not checked: an AI species above both
    thresholds, or a person or vehicle above the detection threshold. A box
    under the threshold never matches, and neither does an AI label a
    person overruled. "empty" matches photos on which nothing is visible:
    unchecked without a visible box, or checked with nothing recorded.
    """
    shown = []
    if names:
        shown += [
            and_(
                Image.is_verified == False,
                Image.id.in_(
                    _visible_detections()
                    .join(Classification, Classification.detection_id == Detection.id)
                    .where(Classification.species.in_(names), classification_passes_threshold())
                ),
            ),
            and_(
                Image.is_verified == False,
                Image.id.in_(
                    _visible_detections().where(
                        Detection.category.in_(names),
                        Detection.category.in_(["person", "vehicle"]),
                    )
                ),
            ),
            and_(
                Image.is_verified == True,
                Image.id.in_(
                    select(HumanObservation.image_id).where(HumanObservation.species.in_(names))
                ),
            ),
        ]
    if empty:
        shown.append(
            or_(
                and_(
                    Image.is_verified == False,
                    ~has_visible_person_or_vehicle(),
                    ~has_visible_animal(),
                ),
                and_(
                    Image.is_verified == True,
                    ~Image.id.in_(select(HumanObservation.image_id)),
                ),
            )
        )
    return or_(*shown) if shown else None
