"""Give the server a default language.

A user who never chose a language follows it, so users.language_chosen
remembers who did. Saving the server's language copies it to everybody else
(routers/admin.py), and users.language stays the one column to read.

Until now only a choice could make a user's language something else than
English, so those users have chosen.

Revision ID: 20261215_server_language
Revises: 20261213_user_language
Create Date: 2026-12-15

"""
from alembic import op
import sqlalchemy as sa


revision = '20261215_server_language'
down_revision = '20261213_user_language'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        'server_settings',
        sa.Column('language', sa.String(35), nullable=False, server_default='en'),
    )
    op.add_column(
        'users',
        sa.Column('language_chosen', sa.Boolean(), nullable=False, server_default='false'),
    )
    op.execute("UPDATE users SET language_chosen = true WHERE language <> 'en'")


def downgrade() -> None:
    op.drop_column('users', 'language_chosen')
    op.drop_column('server_settings', 'language')
