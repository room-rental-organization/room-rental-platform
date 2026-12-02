"""Add match attribution and marketplace analytics indexes."""

from alembic import op
import sqlalchemy as sa


revision = "20261203_01"
down_revision = "20261202_06"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "vacancy_match_exposures",
        sa.Column(
            "exposure_id",
            sa.BigInteger(),
            sa.Identity(always=True),
            nullable=False,
        ),
        sa.Column("tenant_id", sa.BigInteger(), nullable=False),
        sa.Column("vacancy_id", sa.BigInteger(), nullable=False),
        sa.Column("exposure_date", sa.Date(), nullable=False),
        sa.Column(
            "exposed_at",
            sa.DateTime(),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["users.user_id"],
            name="vacancy_match_exposures_tenant_id_fkey",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["vacancy_id"],
            ["vacancies.vacancy_id"],
            name="vacancy_match_exposures_vacancy_id_fkey",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("exposure_id"),
        sa.UniqueConstraint(
            "tenant_id",
            "vacancy_id",
            "exposure_date",
            name="vacancy_match_exposures_tenant_vacancy_date_key",
        ),
    )
    op.create_index(
        "vacancy_match_exposures_date_idx",
        "vacancy_match_exposures",
        ["exposure_date", "exposure_id"],
    )
    op.create_index(
        "contact_requests_requested_at_idx",
        "contact_requests",
        ["requested_at", "request_id"],
    )
    op.create_index(
        "users_created_at_idx",
        "users",
        ["created_at", "user_id"],
    )
    op.add_column(
        "contact_requests",
        sa.Column("match_exposure_id", sa.BigInteger(), nullable=True),
    )
    op.create_foreign_key(
        "contact_requests_match_exposure_id_fkey",
        "contact_requests",
        "vacancy_match_exposures",
        ["match_exposure_id"],
        ["exposure_id"],
        ondelete="SET NULL",
    )
    op.create_unique_constraint(
        "contact_requests_match_exposure_id_key",
        "contact_requests",
        ["match_exposure_id"],
    )
    op.create_index(
        "vacancy_events_type_occurred_idx",
        "vacancy_events",
        ["event_type", "occurred_at", "vacancy_id"],
    )
    op.create_index(
        "lead_stage_history_stage_changed_idx",
        "lead_stage_history",
        ["to_stage", "changed_at", "lead_id"],
    )
    op.create_index(
        "contact_request_history_actor_changed_idx",
        "contact_request_history",
        ["actor_user_id", "changed_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "users_created_at_idx",
        table_name="users",
    )
    op.drop_index(
        "contact_requests_requested_at_idx",
        table_name="contact_requests",
    )
    op.drop_index(
        "contact_request_history_actor_changed_idx",
        table_name="contact_request_history",
    )
    op.drop_index(
        "lead_stage_history_stage_changed_idx",
        table_name="lead_stage_history",
    )
    op.drop_index(
        "vacancy_events_type_occurred_idx",
        table_name="vacancy_events",
    )
    op.drop_constraint(
        "contact_requests_match_exposure_id_key",
        "contact_requests",
        type_="unique",
    )
    op.drop_constraint(
        "contact_requests_match_exposure_id_fkey",
        "contact_requests",
        type_="foreignkey",
    )
    op.drop_column("contact_requests", "match_exposure_id")
    op.drop_index(
        "vacancy_match_exposures_date_idx",
        table_name="vacancy_match_exposures",
    )
    op.drop_table("vacancy_match_exposures")
