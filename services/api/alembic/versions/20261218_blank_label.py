"""Give the boxes SpeciesNet called blank the label "blank".

Until now a prediction without a row in the project's label list got the
label "unknown animal", and SpeciesNet's own "blank" (no animal in this box)
has no taxon, so it never had a row. The worker now stores "blank" for it
(shared/taxonomy.py), which no screen, count, alert or export reads as an
animal (shared/nothing_here.py). This gives the boxes that are already stored
the same label, from the answer kept in raw_prediction.

Only the AI's label changes. What a person recorded is in
human_observations and stays as it is.

Revision ID: 20261218_blank_label
Revises: 20261215_server_language
Create Date: 2026-12-18

"""
from alembic import op


revision = '20261218_blank_label'
down_revision = '20261215_server_language'
branch_labels = None
depends_on = None

# SpeciesNet's blank line is "<uuid>;;;;;;blank": no taxon, the name blank.
BLANK_PREDICTION = '%;;;;;;blank'


def upgrade() -> None:
    op.execute(
        f"UPDATE classifications SET species = 'blank' WHERE raw_prediction LIKE '{BLANK_PREDICTION}'"
    )


def downgrade() -> None:
    op.execute(
        f"UPDATE classifications SET species = 'unknown animal' WHERE raw_prediction LIKE '{BLANK_PREDICTION}'"
    )
