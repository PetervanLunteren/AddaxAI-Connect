"""A bulk upload's number within its project.

People call an upload by a number ("Upload 12"). The row id runs over the
whole server, so a project's uploads showed gaps where other projects'
uploads fell. `number` counts 1, 2, 3 per project, is given once at
creation and never changes, also when an upload is deleted.

Existing uploads are numbered in the order they were created.

Revision ID: 20261130_bulk_upload_number
Revises: 20261127_deployment_last_day_set
Create Date: 2026-11-30

"""
from alembic import op
import sqlalchemy as sa


revision = '20261130_bulk_upload_number'
down_revision = '20261127_deployment_last_day_set'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('bulk_upload_jobs', sa.Column('number', sa.Integer(), nullable=True))
    op.execute("""
        UPDATE bulk_upload_jobs AS j
        SET number = n.number
        FROM (
            SELECT id, row_number() OVER (PARTITION BY project_id ORDER BY id) AS number
            FROM bulk_upload_jobs
        ) AS n
        WHERE n.id = j.id
    """)
    op.alter_column('bulk_upload_jobs', 'number', nullable=False)
    op.create_unique_constraint(
        'uq_bulk_upload_jobs_project_number', 'bulk_upload_jobs', ['project_id', 'number'],
    )


def downgrade() -> None:
    op.drop_constraint('uq_bulk_upload_jobs_project_number', 'bulk_upload_jobs', type_='unique')
    op.drop_column('bulk_upload_jobs', 'number')
