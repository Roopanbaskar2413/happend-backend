"""Baseline: the schema as it stood before migrations were added.

Generated from app/orm.py. Databases that were built by the old
`create_all()` startup already have these tables; the startup runner stamps
them at this revision instead of running it (see app/migrations_runner.py).

Revision ID: 0001_baseline
Revises:
Create Date: 2026-12-17
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = '0001_baseline'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('stay_selections',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('city', sa.String(), nullable=False),
    sa.Column('stay_id', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('stay_selections', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_stay_selections_city'), ['city'], unique=False)
        batch_op.create_index(batch_op.f('ix_stay_selections_created_at'), ['created_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_stay_selections_stay_id'), ['stay_id'], unique=False)

    op.create_table('users',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('email', sa.String(), nullable=False),
    sa.Column('password_hash', sa.String(), nullable=False),
    sa.Column('email_verified', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_users_email'), ['email'], unique=True)

    op.create_table('email_tokens',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('user_id', sa.String(), nullable=False),
    sa.Column('purpose', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('used_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('email_tokens', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_email_tokens_user_id'), ['user_id'], unique=False)

    op.create_table('saved_plans',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('user_id', sa.String(), nullable=False),
    sa.Column('email', sa.String(), nullable=False),
    sa.Column('city', sa.String(), nullable=False),
    sa.Column('arrival_date', sa.String(), nullable=False),
    sa.Column('departure_date', sa.String(), nullable=False),
    sa.Column('itinerary_json', sa.JSON(), nullable=False),
    sa.Column('plan_request_json', sa.JSON(), nullable=False),
    sa.Column('status', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('reminder_sent_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('saved_plans', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_saved_plans_email'), ['email'], unique=False)
        batch_op.create_index(batch_op.f('ix_saved_plans_user_id'), ['user_id'], unique=False)

    op.create_table('sessions',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('user_id', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('sessions', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_sessions_user_id'), ['user_id'], unique=False)

    op.create_table('memories',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('saved_plan_id', sa.String(), nullable=False),
    sa.Column('user_id', sa.String(), nullable=False),
    sa.Column('summary_json', sa.JSON(), nullable=False),
    sa.Column('music_key', sa.String(), nullable=True),
    sa.Column('music_backend', sa.String(), nullable=True),
    sa.Column('music_content_type', sa.String(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['saved_plan_id'], ['saved_plans.id'], ),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('memories', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_memories_saved_plan_id'), ['saved_plan_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_memories_user_id'), ['user_id'], unique=False)

    op.create_table('plan_shares',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('saved_plan_id', sa.String(), nullable=False),
    sa.Column('shared_with_email', sa.String(), nullable=False),
    sa.Column('role', sa.String(), nullable=False),
    sa.Column('edit_requested', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['saved_plan_id'], ['saved_plans.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('plan_shares', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_plan_shares_saved_plan_id'), ['saved_plan_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_plan_shares_shared_with_email'), ['shared_with_email'], unique=False)

    op.create_table('memory_photos',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('memory_id', sa.String(), nullable=False),
    sa.Column('storage_key', sa.String(), nullable=False),
    sa.Column('storage_backend', sa.String(), nullable=False),
    sa.Column('original_filename', sa.String(), nullable=False),
    sa.Column('content_type', sa.String(), nullable=False),
    sa.Column('size_bytes', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['memory_id'], ['memories.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('memory_photos', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_memory_photos_memory_id'), ['memory_id'], unique=False)

    op.create_table('memory_stories',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('memory_id', sa.String(), nullable=False),
    sa.Column('text', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['memory_id'], ['memories.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('memory_stories', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_memory_stories_memory_id'), ['memory_id'], unique=False)



def downgrade() -> None:
    with op.batch_alter_table('memory_stories', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_memory_stories_memory_id'))

    op.drop_table('memory_stories')
    with op.batch_alter_table('memory_photos', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_memory_photos_memory_id'))

    op.drop_table('memory_photos')
    with op.batch_alter_table('plan_shares', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_plan_shares_shared_with_email'))
        batch_op.drop_index(batch_op.f('ix_plan_shares_saved_plan_id'))

    op.drop_table('plan_shares')
    with op.batch_alter_table('memories', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_memories_user_id'))
        batch_op.drop_index(batch_op.f('ix_memories_saved_plan_id'))

    op.drop_table('memories')
    with op.batch_alter_table('sessions', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_sessions_user_id'))

    op.drop_table('sessions')
    with op.batch_alter_table('saved_plans', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_saved_plans_user_id'))
        batch_op.drop_index(batch_op.f('ix_saved_plans_email'))

    op.drop_table('saved_plans')
    with op.batch_alter_table('email_tokens', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_email_tokens_user_id'))

    op.drop_table('email_tokens')
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_users_email'))

    op.drop_table('users')
    with op.batch_alter_table('stay_selections', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_stay_selections_stay_id'))
        batch_op.drop_index(batch_op.f('ix_stay_selections_created_at'))
        batch_op.drop_index(batch_op.f('ix_stay_selections_city'))

    op.drop_table('stay_selections')
