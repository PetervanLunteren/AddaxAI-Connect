"""Give each user a language.

The web app, the emails and the Telegram messages follow it
(shared/i18n.py). Every existing user gets 'en', so nobody's app changes by
itself on an update.

The value is a BCP 47 language tag, which asks for room for 35 characters.

Revision ID: 20261213_user_language
Revises: 20261209_camera_is_placeholder
Create Date: 2026-12-13

"""
from alembic import op
import sqlalchemy as sa


revision = '20261213_user_language'
down_revision = '20261209_camera_is_placeholder'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        'users',
        sa.Column('language', sa.String(35), nullable=False, server_default='en'),
    )


def downgrade() -> None:
    op.drop_column('users', 'language')
