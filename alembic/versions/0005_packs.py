"""Immutable, versioned application packs.

Revision ID: 0005_packs
Revises: 0004_submissions
Create Date: 2026-12-06

Each correction creates a new pack version. The stored payload is never
updated, so the exact pack handed to a worker can be reproduced later.
 07:28:01.770235

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0005_packs'
down_revision: Union[str, Sequence[str], None] = '0004_submissions'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('application_packs',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('worker_id', sa.String(length=36), nullable=False),
    sa.Column('scheme_id', sa.String(length=80), nullable=False),
    sa.Column('scheme_version', sa.String(length=30), nullable=False),
    sa.Column('template_version', sa.String(length=30), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('input_hash', sa.String(length=64), nullable=False),
    sa.Column('language', sa.String(length=8), nullable=False),
    sa.Column('payload', sa.JSON(), nullable=False),
    sa.Column('created_by', sa.String(length=120), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['worker_id'], ['workers.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('worker_id', 'scheme_id', 'version', name='uq_worker_scheme_pack_version')
    )
    with op.batch_alter_table('application_packs', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_application_packs_scheme_id'), ['scheme_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_application_packs_worker_id'), ['worker_id'], unique=False)



def downgrade() -> None:
    with op.batch_alter_table('application_packs', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_application_packs_worker_id'))
        batch_op.drop_index(batch_op.f('ix_application_packs_scheme_id'))

    op.drop_table('application_packs')
