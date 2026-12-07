"""
Report and remove leftover project covers and camera reference photos.

Run it once on a server after the update that put these files behind the
login (addax-audit #12, findings 1 and 2). It answers two questions about
the two host folders, data/project-images and data/reference-images:

  - Which files belong to nothing? Before that update, deleting a camera or
    a project left its reference photos on disk. Nobody can reach them any
    more, but they are still there and still go into the backup. A file is a
    leftover when no camera or project row names it.
  - Was the upload ever misused? Until that update the stored file kept the
    extension of the upload, so a file ending in .html or .js could be put
    there. Every file that does not end in .jpg, .jpeg or .png is listed.
    One that is still in use is only reported, to look at by hand: it is
    served as a picture now and can do no harm.

With --apply the leftovers are deleted. Files in use are never touched. A
second run finds nothing left, so it is safe to run again.

Usage (on a server, dry run first):
    docker compose exec -T api python /app/scripts/clean_uploaded_images.py
    docker compose exec -T api python /app/scripts/clean_uploaded_images.py --apply
"""
import argparse
import asyncio
import os
import sys
from typing import Iterable, List, Tuple

# Add parent directory to path for imports (matches the other scripts).
sys.path.insert(0, "/app")

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png"}


def sort_files(on_disk: Iterable[str], in_use: Iterable[str]) -> Tuple[List[str], List[str]]:
    """Return (leftovers, files with an extension that is not an image's)."""
    leftovers = sorted(set(on_disk) - set(in_use))
    odd = sorted(
        name for name in on_disk
        if os.path.splitext(name)[1].lower() not in IMAGE_EXTENSIONS
    )
    return leftovers, odd


async def run(apply: bool) -> None:
    from sqlalchemy import select

    from shared.database import AsyncSessionLocal
    from shared.models import Camera, Project
    from utils.image_processing import PROJECT_IMAGES_DIR, REFERENCE_IMAGES_DIR

    folders = [
        (REFERENCE_IMAGES_DIR, Camera.reference_image_path, Camera.reference_thumbnail_path),
        (PROJECT_IMAGES_DIR, Project.image_path, Project.thumbnail_path),
    ]
    async with AsyncSessionLocal() as db:
        for directory, image_column, thumbnail_column in folders:
            # The folder first and the rows after it, so a photo uploaded
            # while this runs is either not listed or already in use.
            on_disk = [
                name for name in os.listdir(directory)
                if os.path.isfile(os.path.join(directory, name))
            ]
            rows = (await db.execute(select(image_column, thumbnail_column))).all()
            in_use = {name for row in rows for name in row if name}
            leftovers, odd = sort_files(on_disk, in_use)

            print(f"{directory}: {len(on_disk)} files, {len(in_use)} in use, {len(leftovers)} leftover.")
            for name in odd:
                state = "leftover" if name in leftovers else "IN USE, look at it by hand"
                print(f"  not an image extension: {name} ({state})")
            for name in leftovers:
                print(f"  leftover: {name}")
                if apply:
                    os.remove(os.path.join(directory, name))
            if apply and leftovers:
                print(f"  Deleted {len(leftovers)} files.")

    if not apply:
        print("Dry run, nothing deleted. Run with --apply to delete the leftovers.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--apply", action="store_true", help="delete; without it this is a dry run")
    args = parser.parse_args()
    asyncio.run(run(args.apply))


if __name__ == "__main__":
    main()
