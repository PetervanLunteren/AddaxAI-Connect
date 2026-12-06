"""Give each project a language for its species names.

A model file can carry a name per class in other languages
(shared/label_names.py). A project picks one of them, or 'original' for the
model's own class names. Every existing project gets 'original', which is how
its names showed until now.

The value is a BCP 47 language tag, which asks for room for 35 characters.

Revision ID: 20261206_project_label_language
Revises: 20261201_bulk_upload_totals
Create Date: 2026-12-06

"""
from alembic import op
import sqlalchemy as sa


revision = '20261206_project_label_language'
down_revision = '20261201_bulk_upload_totals'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        'projects',
        sa.Column('label_language', sa.String(35), nullable=False, server_default='original'),
    )


def downgrade() -> None:
    op.drop_column('projects', 'label_language')
