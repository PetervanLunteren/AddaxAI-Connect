"""
Which photos a statistic counts.

Every count of photos or animals, in the app and in the email reports,
reads the same photos: those of the project, not hidden, inside the dates
and at the sites that were asked for. This module is the one definition,
so a new rule for "which photos count" is added here and nowhere else.

The functions return SQLAlchemy clauses and run no query, so the async API
and the sync notification jobs use the same ones. The raw SQL of the
independence CTE (independence_filter.py) carries the same rules in its own
text.
"""
from datetime import datetime
from typing import List, Optional, Tuple

from sqlalchemy import func, select

from shared.label_source import DEFAULT_LABEL_SOURCE, LabelScope, label_scope
from shared.models import Camera, Classification, Deployment, Detection, HumanObservation, Image


def site_image_clause(site_id_list: List[int]):
    """Restrict images to a set of sites through each image's deployment.

    Time-correct: an image counts for the site its deployment stood at
    when captured, not the camera's current site. Images without a
    deployment are excluded, fail closed.
    """
    return Image.deployment_id.in_(
        select(Deployment.id).where(Deployment.site_id.in_(site_id_list))
    )


def counted_image_filters(
    project_ids: List[int],
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    site_ids: Optional[List[int]] = None,
    placed_only: bool = False,
) -> list:
    """The photos that count: of these projects, not hidden, from start_date
    up to end_date, at these sites. placed_only leaves out photos without a
    site. The query joins Camera."""
    filters = [Camera.project_id.in_(project_ids), Image.is_hidden == False]
    if start_date:
        filters.append(Image.captured_at >= start_date)
    if end_date:
        filters.append(Image.captured_at <= end_date)
    if site_ids:
        filters.append(site_image_clause(site_ids))
    if placed_only:
        filters.append(Image.deployment_id.isnot(None))
    return filters


def ai_image_filters(scope: LabelScope) -> list:
    """The is_verified predicate for the AI branches. Empty when the source
    reads the AI rows of every image, verified ones included."""
    return [] if scope.ai_all_images else [Image.is_verified == False]


def branch_filters(
    project_ids: List[int],
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    site_ids: Optional[List[int]] = None,
    species_filter: Optional[str] = None,
    scope: Optional[LabelScope] = None,
    placed_only: bool = False,
) -> Tuple[list, list, list]:
    """The filters of the three branches every photo-by-photo count has:
    human observations, AI species, AI person and vehicle.

    All three read the photos of counted_image_filters. They differ in whose
    labels they read and in the column a species filter looks at. The
    thresholds on the AI rows are the caller's.
    """
    scope = scope or label_scope(DEFAULT_LABEL_SOURCE)
    images = counted_image_filters(project_ids, start_date, end_date, site_ids, placed_only)

    verified = [Image.is_verified == True, *images]
    unverified = [*ai_image_filters(scope), *images]
    pv = [*ai_image_filters(scope), *images, Detection.category.in_(['person', 'vehicle'])]
    if species_filter:
        wanted = species_filter.lower()
        verified.append(func.lower(HumanObservation.species) == wanted)
        unverified.append(func.lower(Classification.species) == wanted)
        pv.append(func.lower(Detection.category) == wanted)
    return verified, unverified, pv
