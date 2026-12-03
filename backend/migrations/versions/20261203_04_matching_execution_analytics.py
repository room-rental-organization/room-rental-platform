"""Persist anonymous matching execution aggregates."""

from alembic import op
import sqlalchemy as sa


revision = "20261203_04"
down_revision = "20261203_03"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "matching_executions",
        sa.Column(
            "execution_id",
            sa.BigInteger().with_variant(sa.Integer, "sqlite"),
            sa.Identity(always=True),
            nullable=False,
        ),
        sa.Column("direction", sa.String(length=24), nullable=False),
        sa.Column(
            "executed_at",
            sa.DateTime(),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("eligible_candidates", sa.Integer(), nullable=False),
        sa.Column("returned_matches", sa.Integer(), nullable=False),
        sa.Column("execution_time_ms", sa.Integer(), nullable=False),
        sa.Column("scored_matches", sa.Integer(), nullable=False),
        sa.Column("score_sum", sa.Numeric(14, 2), nullable=False),
        sa.Column("score_0_20", sa.Integer(), nullable=False),
        sa.Column("score_20_40", sa.Integer(), nullable=False),
        sa.Column("score_40_60", sa.Integer(), nullable=False),
        sa.Column("score_60_80", sa.Integer(), nullable=False),
        sa.Column("score_80_100", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "direction IN ('tenant_discovery', 'landlord_candidates')",
            name="matching_executions_direction_check",
        ),
        sa.CheckConstraint(
            "eligible_candidates >= 0 AND returned_matches >= 0 "
            "AND execution_time_ms >= 0 AND scored_matches >= 0 "
            "AND score_0_20 >= 0 AND score_20_40 >= 0 "
            "AND score_40_60 >= 0 AND score_60_80 >= 0 "
            "AND score_80_100 >= 0 "
            "AND scored_matches = returned_matches "
            "AND score_0_20 + score_20_40 + score_40_60 + "
            "score_60_80 + score_80_100 = scored_matches",
            name="matching_executions_counts_check",
        ),
        sa.PrimaryKeyConstraint("execution_id"),
    )
    op.create_index(
        "matching_executions_executed_at_idx",
        "matching_executions",
        ["executed_at", "execution_id"],
    )
    op.create_index(
        "notification_delivery_attempts_attempted_at_idx",
        "notification_delivery_attempts",
        ["attempted_at", "delivery_attempt_id"],
    )
    op.create_index(
        "rental_interest_notifications_created_at_idx",
        "rental_interest_notifications",
        ["created_at", "notification_id"],
    )
    op.create_index(
        "vacancy_match_exposures_exposed_at_idx",
        "vacancy_match_exposures",
        ["exposed_at", "exposure_id"],
    )
    op.create_index(
        "contact_requests_tenant_vacancy_requested_idx",
        "contact_requests",
        ["tenant_id", "vacancy_id", "requested_at", "request_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "contact_requests_tenant_vacancy_requested_idx",
        table_name="contact_requests",
    )
    op.drop_index(
        "vacancy_match_exposures_exposed_at_idx",
        table_name="vacancy_match_exposures",
    )
    op.drop_index(
        "rental_interest_notifications_created_at_idx",
        table_name="rental_interest_notifications",
    )
    op.drop_index(
        "notification_delivery_attempts_attempted_at_idx",
        table_name="notification_delivery_attempts",
    )
    op.drop_index(
        "matching_executions_executed_at_idx",
        table_name="matching_executions",
    )
    op.drop_table("matching_executions")
