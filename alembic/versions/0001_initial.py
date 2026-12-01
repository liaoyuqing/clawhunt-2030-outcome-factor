"""create opportunities and company_match_stats

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-01
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "opportunities",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("org_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("site_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("counterparty_org_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("counterparty_rating", sa.Integer(), nullable=True),
        sa.CheckConstraint(
            "status in ('open', 'on_hold', 'closed_won', 'closed_lost')",
            name="ck_opportunities_status_allowed",
        ),
        sa.CheckConstraint(
            "counterparty_rating is null or (counterparty_rating between 1 and 5)",
            name="ck_opportunities_rating_range",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_opportunities"),
    )
    op.create_index("ix_opportunities_org_id", "opportunities", ["org_id"], unique=False)
    op.create_index(
        "ix_opportunities_org_company_status_closed",
        "opportunities",
        ["org_id", "company_id", "status", "closed_at"],
        unique=False,
    )

    op.create_table(
        "company_match_stats",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("org_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("site_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("window_days", sa.Integer(), nullable=False),
        sa.Column("window_start", sa.Date(), nullable=False),
        sa.Column("closed_count", sa.Integer(), nullable=False),
        sa.Column("won_count", sa.Integer(), nullable=False),
        sa.Column("rating_count", sa.Integer(), nullable=False),
        sa.Column("deal_rate_raw", sa.Float(), nullable=True),
        sa.Column("deal_rate_smoothed", sa.Float(), nullable=True),
        sa.Column("satisfaction_mean", sa.Float(), nullable=True),
        sa.Column("satisfaction_norm", sa.Float(), nullable=False),
        sa.Column("satisfaction_shrunk", sa.Float(), nullable=True),
        sa.Column("outcome_factor", sa.Float(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "outcome_factor >= 0 and outcome_factor <= 1",
            name="ck_company_match_stats_factor_range",
        ),
        sa.CheckConstraint(
            "won_count <= closed_count",
            name="ck_company_match_stats_counts",
        ),
        sa.CheckConstraint(
            "closed_count >= 0 and won_count >= 0 and rating_count >= 0",
            name="ck_company_match_stats_non_negative",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_company_match_stats"),
        sa.UniqueConstraint(
            "org_id", "company_id", name="uq_company_match_stats_org_company"
        ),
    )
    op.create_index(
        "ix_company_match_stats_org_id", "company_match_stats", ["org_id"], unique=False
    )
    op.create_index(
        "ix_company_match_stats_org_factor",
        "company_match_stats",
        ["org_id", "outcome_factor"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_company_match_stats_org_factor", table_name="company_match_stats")
    op.drop_index("ix_company_match_stats_org_id", table_name="company_match_stats")
    op.drop_table("company_match_stats")
    op.drop_index(
        "ix_opportunities_org_company_status_closed", table_name="opportunities"
    )
    op.drop_index("ix_opportunities_org_id", table_name="opportunities")
    op.drop_table("opportunities")

