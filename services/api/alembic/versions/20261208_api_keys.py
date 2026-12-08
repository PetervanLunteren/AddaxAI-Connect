"""API keys for the public API.

Another platform reads /api/v1 with a key. A key belongs to a project, or to
the whole server when project_id is NULL. Only a SHA-256 of the key is kept.
Revoking a key deletes its row, so there is no revoked column.

Revision ID: 20261208_api_keys
Revises: 20261206_project_label_language
Create Date: 2026-12-08

"""
from alembic import op
import sqlalchemy as sa


revision = '20261208_api_keys'
down_revision = '20261206_project_label_language'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'api_keys',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('project_id', sa.Integer(), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=True, index=True),
        sa.Column('name', sa.String(100), nullable=False),
        sa.Column('key_hash', sa.String(64), nullable=False, unique=True),
        sa.Column('key_hint', sa.String(4), nullable=False),
        sa.Column('scopes', sa.JSON(), nullable=False),
        sa.Column('created_by_user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_used_at', sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_table('api_keys')
