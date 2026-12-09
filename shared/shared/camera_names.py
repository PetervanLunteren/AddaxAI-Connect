"""
The one rule for the name of a camera where it stands as the camera of a
photo, a deployment or an upload.

A placeholder camera (cameras.is_placeholder) is made by a bulk upload to a
chosen site that named no camera. To the user it is no camera, so it has no
name: the reader gets NULL and prints "Not known". Every other camera goes by
its device_id. Export files are the exception and keep the device_id, because
a file needs an id.

Leaving a placeholder out of a list or a count is not here: that is the plain
condition `Camera.is_placeholder.is_(False)`, or `NOT c.is_placeholder`.

Given in three forms, for the three kinds of callers, and a database test
pins that all say the same (tests/db_api/test_placeholder_cameras.py):

- SHOWN_NAME_SQL for queries written as text, with the cameras row as `c`.
- shown_name for queries built with SQLAlchemy.
- shown_name_of() for a loaded Camera.
"""
from typing import Optional

from sqlalchemy import case, null
from sqlalchemy.sql.elements import ColumnElement

from .models import Camera

SHOWN_NAME_SQL = "CASE WHEN c.is_placeholder THEN NULL ELSE c.device_id END"

shown_name: ColumnElement = case((Camera.is_placeholder, null()), else_=Camera.device_id)


def shown_name_of(camera: Camera) -> Optional[str]:
    return None if camera.is_placeholder else camera.device_id
