"""
Tag photos whose verification may be a copy of the photo before.

Until v0.24.1 the photo window kept the previous photo and its form on screen
while the next one loaded. A second Enter or 0 in that moment saved the old
rows onto the next photo, which nobody had seen (SPW, Nov 2026). The fix
stops new cases. This script finds the old ones, so a person can look again.

A verified photo is suspect when all of this holds:

  - The same person verified another photo at most 5 seconds before it, in
    any project.
  - Its rows are exactly the rows of that previous photo: species, count,
    sex, life stage and behaviour.
  - The rows do not fit what the AI showed for this photo: none of their
    species is among the AI labels, or the photo is saved as empty while the
    AI showed something.

What the AI showed follows the photo window: a detection at or above the
project's detection threshold, and for an animal a species guess at or above
its species threshold. The thresholds of today are used, not those of the day
of the save.

The list is not exact. It holds honest quick work too, such as "hare" on a
photo the AI calls "lagomorph" several times in a row. And it misses a copy
with the right species but a wrong count, sex or age. So nothing is changed
but a tag: a suspect photo gets the image tag "check verification" and stays
verified with its rows. Filter Images on that tag to go through them.

A second run tags nothing new. A photo that was edited and verified again has
a new date and is judged on that. Run it once per server: a tag that a person
took off would come back on a later run.

Usage (on a server, dry run first):
    docker compose exec -T api python /app/scripts/flag_copied_verifications.py
    docker compose exec -T api python /app/scripts/flag_copied_verifications.py --apply
    docker compose exec -T api python /app/scripts/flag_copied_verifications.py --project-id 1

Take the tag off every photo again (dry run first):
    docker compose exec -T api python /app/scripts/flag_copied_verifications.py --remove
    docker compose exec -T api python /app/scripts/flag_copied_verifications.py --remove --apply
"""
import argparse
import asyncio
import sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, FrozenSet, List, Optional, Sequence, Tuple

# Add parent directory to path for imports (matches the other scripts).
sys.path.insert(0, "/app")

TAG = "check verification"
MAX_GAP_SECONDS = 5

# One human row: species, count, sex, life stage, behaviour.
Row = Tuple[str, int, str, str, str]


@dataclass(frozen=True)
class Save:
    image_id: int
    user_id: int
    verified_at: datetime
    rows: Tuple[Row, ...]        # sorted, so two saves compare as a whole
    ai_labels: FrozenSet[str]    # what the photo window showed for this photo


def fits_ai(save: Save) -> bool:
    """True when the rows could come from this photo's own AI suggestion."""
    if not save.rows:
        return not save.ai_labels
    return any(row[0] in save.ai_labels for row in save.rows)


def find_suspects(saves: Sequence[Save]) -> List[int]:
    """Ids of the photos whose rows look copied from the save before."""
    by_user: Dict[int, List[Save]] = defaultdict(list)
    for save in saves:
        by_user[save.user_id].append(save)

    suspects = []
    for user_saves in by_user.values():
        user_saves.sort(key=lambda s: (s.verified_at, s.image_id))
        for previous, save in zip(user_saves, user_saves[1:]):
            gap = (save.verified_at - previous.verified_at).total_seconds()
            if gap <= MAX_GAP_SECONDS and save.rows == previous.rows and not fits_ai(save):
                suspects.append(save.image_id)
    return sorted(suspects)


async def load_saves(db) -> List[Save]:
    """Every verified photo, of all projects: a person's previous save can be
    in another project."""
    from sqlalchemy import select

    from shared.classification_threshold import effective_classification_threshold
    from shared.models import Camera, Classification, Detection, HumanObservation, Image, Project

    verified = (Image.is_verified.is_(True), Image.verified_at.isnot(None),
                Image.verified_by_user_id.isnot(None))

    images = (await db.execute(
        select(Image.id, Image.verified_by_user_id, Image.verified_at,
               Project.detection_threshold, Project.classification_thresholds)
        .join(Camera, Camera.id == Image.camera_id)
        .join(Project, Project.id == Camera.project_id)
        .where(*verified)
    )).all()

    rows: Dict[int, List[Row]] = defaultdict(list)
    for o in (await db.execute(
        select(HumanObservation.image_id, HumanObservation.species, HumanObservation.count,
               HumanObservation.sex, HumanObservation.life_stage, HumanObservation.behavior)
        .join(Image, Image.id == HumanObservation.image_id)
        .where(*verified)
    )).all():
        rows[o.image_id].append((o.species, o.count, o.sex, o.life_stage, o.behavior))

    # Detections with their species guesses, the first guess first.
    detections: Dict[int, List[Tuple[int, str, float, Optional[str], Optional[float]]]] = defaultdict(list)
    for d in (await db.execute(
        select(Detection.image_id, Detection.id, Detection.category, Detection.confidence,
               Classification.species, Classification.confidence.label("species_confidence"))
        .join(Image, Image.id == Detection.image_id)
        .outerjoin(Classification, Classification.detection_id == Detection.id)
        .where(*verified)
        .order_by(Detection.id, Classification.id)
    )).all():
        detections[d.image_id].append((d.id, d.category, d.confidence, d.species, d.species_confidence))

    saves = []
    for image in images:
        labels = set()
        hidden = set()   # animal detections whose first guess is under its threshold
        seen = set()
        for detection_id, category, confidence, species, species_confidence in detections[image.id]:
            first_guess = detection_id not in seen
            seen.add(detection_id)
            if confidence < image.detection_threshold:
                continue
            if category in ("person", "vehicle"):
                labels.add(category)
            if species is None:
                continue
            if first_guess and category == "animal" and species_confidence < effective_classification_threshold(
                image.classification_thresholds, species,
            ):
                hidden.add(detection_id)
            if detection_id not in hidden:
                labels.add(species)
        saves.append(Save(
            image_id=image.id,
            user_id=image.verified_by_user_id,
            verified_at=image.verified_at,
            rows=tuple(sorted(rows[image.id])),
            ai_labels=frozenset(labels),
        ))
    return saves


def describe(save: Save) -> str:
    rows = "; ".join(
        f"{species} x{count}" + "".join(f" {v}" for v in (sex, life_stage, behavior) if v != "unknown")
        for species, count, sex, life_stage, behavior in save.rows
    ) or "empty"
    return f"saved as [{rows}], AI showed [{', '.join(sorted(save.ai_labels)) or 'nothing'}]"


async def flag(db, apply: bool, project_id: Optional[int]) -> None:
    from sqlalchemy import select

    from shared.models import Camera, Image
    from utils.tags import normalize_tags

    saves = {s.image_id: s for s in await load_saves(db)}
    suspect_ids = find_suspects(list(saves.values()))

    query = (
        select(Image, Camera.project_id)
        .join(Camera, Camera.id == Image.camera_id)
        .where(Image.id.in_(suspect_ids))
        .order_by(Camera.project_id, Image.verified_at)
    )
    if project_id is not None:
        query = query.where(Camera.project_id == project_id)
    found = (await db.execute(query)).all() if suspect_ids else []

    per_project: Dict[int, int] = defaultdict(int)
    to_tag = []
    for image, image_project_id in found:
        save = saves[image.id]
        print(f"project {image_project_id} {image.uuid} user {save.user_id} "
              f"{save.verified_at:%Y-%m-%d %H:%M:%S}: {describe(save)}")
        per_project[image_project_id] += 1
        if TAG not in (image.tags or []):
            to_tag.append(image)

    print(f"{len(saves)} verified photos looked at, {len(found)} suspect, "
          f"{len(found) - len(to_tag)} of them already tagged.")
    for image_project_id, count in sorted(per_project.items()):
        print(f"  project {image_project_id}: {count}, see /projects/{image_project_id}/images?image_tags={TAG}")
    if not apply:
        print(f'Dry run, nothing written. Run with --apply to add the tag "{TAG}" to {len(to_tag)} photos.')
        return

    for image in to_tag:
        image.tags = normalize_tags([*(image.tags or []), TAG])
    await db.commit()
    print(f'Tagged {len(to_tag)} photos with "{TAG}".')


async def remove(db, apply: bool, project_id: Optional[int]) -> None:
    from sqlalchemy import String, cast, select

    from shared.models import Camera, Image

    # The text match only narrows the rows down, the list check decides.
    query = (
        select(Image)
        .join(Camera, Camera.id == Image.camera_id)
        .where(cast(Image.tags, String).contains(TAG))
    )
    if project_id is not None:
        query = query.where(Camera.project_id == project_id)
    tagged = [image for image in (await db.execute(query)).scalars().all() if TAG in (image.tags or [])]

    print(f'{len(tagged)} photos carry the tag "{TAG}".')
    if not apply:
        print("Dry run, nothing written. Run with --remove --apply to take the tag off.")
        return

    for image in tagged:
        image.tags = [t for t in image.tags if t != TAG]
    await db.commit()
    print(f"Took the tag off {len(tagged)} photos.")


async def run(apply: bool, project_id: Optional[int], removing: bool) -> None:
    from shared.database import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        if removing:
            await remove(db, apply, project_id)
        else:
            await flag(db, apply, project_id)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--apply", action="store_true", help="write; without it this is a dry run")
    parser.add_argument("--remove", action="store_true", help="take the tag off again, where it is")
    parser.add_argument("--project-id", type=int, help="limit to one project")
    args = parser.parse_args()
    asyncio.run(run(args.apply, args.project_id, args.remove))


if __name__ == "__main__":
    main()
