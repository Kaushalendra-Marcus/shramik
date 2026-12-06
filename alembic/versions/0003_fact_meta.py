"""Worker fact provenance and confidence metadata.

Revision ID: 0003_fact_meta
Revises: 0002_security
Create Date: 2026-12-06

Adds ``workers.fact_meta`` for per-fact source, confidence and contradiction
metadata. Existing rows receive an empty object; decisions remain unchanged
until a fact is explicitly re-sourced.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0003_fact_meta'
down_revision: Union[str, Sequence[str], None] = '0002_security'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('workers', schema=None) as batch_op:
        batch_op.add_column(
            sa.Column('fact_meta', sa.JSON(), nullable=False, server_default=sa.text("'{}'"))
        )

    with op.batch_alter_table('eligibility_decisions', schema=None) as batch_op:
        batch_op.add_column(
            sa.Column('input_snapshot', sa.JSON(), nullable=False, server_default=sa.text("'{}'"))
        )
        batch_op.add_column(
            sa.Column('explanation', sa.JSON(), nullable=False, server_default=sa.text("'{}'"))
        )



def downgrade() -> None:
    with op.batch_alter_table('eligibility_decisions', schema=None) as batch_op:
        batch_op.drop_column('explanation')
        batch_op.drop_column('input_snapshot')

    with op.batch_alter_table('workers', schema=None) as batch_op:
        batch_op.drop_column('fact_meta')

