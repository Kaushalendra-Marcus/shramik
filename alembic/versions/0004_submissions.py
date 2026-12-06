"""Application submission receipts and recoverable failures.

Revision ID: 0004_submissions
Revises: 0003_fact_meta
Create Date: 2026-12-06

Stores adapter submission state without any government credentials. A failed
or degraded call keeps its next action so the worker can retry or use the
manual fallback.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0004_submissions'
down_revision: Union[str, Sequence[str], None] = '0003_fact_meta'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('application_submissions',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('worker_id', sa.String(length=36), nullable=False),
    sa.Column('scheme_id', sa.String(length=80), nullable=False),
    sa.Column('provider_id', sa.String(length=60), nullable=False),
    sa.Column('idempotency_key', sa.String(length=120), nullable=False),
    sa.Column('request_hash', sa.String(length=64), nullable=False),
    sa.Column('status', sa.String(length=40), nullable=False),
    sa.Column('receipt_id', sa.String(length=160), nullable=True),
    sa.Column('sandbox', sa.Boolean(), nullable=False),
    sa.Column('attempts', sa.Integer(), nullable=False),
    sa.Column('response', sa.JSON(), nullable=False),
    sa.Column('last_error', sa.String(length=120), nullable=True),
    sa.Column('next_action_hi', sa.Text(), nullable=True),
    sa.Column('next_action_en', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['worker_id'], ['workers.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('application_submissions', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_application_submissions_idempotency_key'), ['idempotency_key'], unique=True)
        batch_op.create_index(batch_op.f('ix_application_submissions_provider_id'), ['provider_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_application_submissions_scheme_id'), ['scheme_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_application_submissions_status'), ['status'], unique=False)
        batch_op.create_index(batch_op.f('ix_application_submissions_worker_id'), ['worker_id'], unique=False)



def downgrade() -> None:
    with op.batch_alter_table('application_submissions', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_application_submissions_worker_id'))
        batch_op.drop_index(batch_op.f('ix_application_submissions_status'))
        batch_op.drop_index(batch_op.f('ix_application_submissions_scheme_id'))
        batch_op.drop_index(batch_op.f('ix_application_submissions_provider_id'))
        batch_op.drop_index(batch_op.f('ix_application_submissions_idempotency_key'))

    op.drop_table('application_submissions')
