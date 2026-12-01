"""Repair bulk upload totals that a restart set too low.

Until this release the bulk worker's recovery after a restart set an
upload's total to the photos analysed so far, also for an upload that was
only waiting for its analysis. The upload then showed as done with too few
photos, 0 for one that had 7,389. The worker is fixed; this corrects the
totals it left behind: a finished upload has at least as many photos as it
created plus the ones it skipped.

It only raises a total. An upload whose photos were deleted later has
fewer photos than its total, and keeps it.

Revision ID: 20261201_bulk_upload_totals
Revises: 20261130_bulk_upload_number
Create Date: 2026-12-01

"""
from alembic import op


revision = '20261201_bulk_upload_totals'
down_revision = '20261130_bulk_upload_number'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        UPDATE bulk_upload_jobs AS j
        SET total_files = j.skipped_files + p.photos
        FROM (
            SELECT bulk_upload_job_id, count(*) AS photos
            FROM images
            WHERE bulk_upload_job_id IS NOT NULL
            GROUP BY bulk_upload_job_id
        ) AS p
        WHERE p.bulk_upload_job_id = j.id
          AND j.status = 'done'
          AND j.total_files < j.skipped_files + p.photos
    """)


def downgrade() -> None:
    # The totals from before were wrong; there is nothing to go back to.
    pass
