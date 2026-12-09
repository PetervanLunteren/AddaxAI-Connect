"""Mark the cameras a bulk upload made for a site.

An upload to a chosen site that names no camera hangs its photos on a camera
row with the device id bulk-cam-<site id>. Until now nothing told that row
from a camera somebody owns, so it showed in every camera list and count.
is_placeholder marks it. Lists and counts leave a marked camera out, and it
has no name on screen (shared/camera_names.py).

The existing rows are found by their device id, which is exactly what
synthetic_device_id in routers/bulk_upload.py writes. A camera somebody
registered by hand under such an id is marked too: it already serves as the
placeholder of that site.

Revision ID: 20261209_camera_is_placeholder
Revises: 20261208_api_keys
Create Date: 2026-12-09

"""
from alembic import op
import sqlalchemy as sa


revision = '20261209_camera_is_placeholder'
down_revision = '20261208_api_keys'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        'cameras',
        sa.Column('is_placeholder', sa.Boolean(), nullable=False, server_default='false'),
    )
    op.execute("UPDATE cameras SET is_placeholder = true WHERE device_id ~ '^bulk-cam-[0-9]+$'")


def downgrade() -> None:
    op.drop_column('cameras', 'is_placeholder')
