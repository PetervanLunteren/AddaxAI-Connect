"""Add the activity log.

One line per action of a person or an API key: who did what, and when. The
API writes it in the same transaction as the change (utils/activity.py).

No foreign keys, on purpose: a deleted user or project must not remove or
change its lines. Each line keeps the names as they were.

Revision ID: 20261220_activity_events
Revises: 20261218_blank_label
Create Date: 2026-12-20

"""
from alembic import op
import sqlalchemy as sa


revision = '20261220_activity_events'
down_revision = '20261218_blank_label'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'activity_events',
        sa.Column('id', sa.BigInteger(), primary_key=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('actor_user_id', sa.Integer(), nullable=True),
        sa.Column('actor_label', sa.String(320), nullable=False),
        sa.Column('project_id', sa.Integer(), nullable=True),
        sa.Column('project_name', sa.String(255), nullable=True),
        sa.Column('action', sa.String(60), nullable=False),
        sa.Column('target_label', sa.Text(), nullable=True),
        sa.Column('details', sa.JSON(), nullable=True),
    )
    op.create_index('ix_activity_events_project_id_id', 'activity_events', ['project_id', 'id'])


def downgrade() -> None:
    op.drop_index('ix_activity_events_project_id_id', table_name='activity_events')
    op.drop_table('activity_events')
