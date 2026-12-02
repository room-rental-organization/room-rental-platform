"""Add append-only vacancy lifecycle event history."""

from alembic import op
import sqlalchemy as sa


revision = "20261201_02"
down_revision = "20261201_01"
branch_labels = None
depends_on = None


_ID_TYPE = sa.Integer().with_variant(sa.BigInteger(), "postgresql")
_VACANCY_STATUSES = (
    "'upcoming', 'open', 'paused', 'filled', 'cancelled', 'expired'"
)


def upgrade() -> None:
    op.create_table(
        "vacancy_events",
        sa.Column(
            "event_id",
            _ID_TYPE,
            sa.Identity(always=True),
            nullable=False,
        ),
        sa.Column("vacancy_id", _ID_TYPE, nullable=False),
        sa.Column("event_type", sa.String(length=16), nullable=False),
        sa.Column("previous_status", sa.String(length=16), nullable=True),
        sa.Column("new_status", sa.String(length=16), nullable=False),
        sa.Column(
            "actor_type",
            sa.String(length=16),
            server_default="user",
            nullable=False,
        ),
        sa.Column("actor_user_id", _ID_TYPE, nullable=True),
        sa.Column(
            "occurred_at",
            sa.DateTime(),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("event_metadata", sa.JSON(), nullable=True),
        sa.CheckConstraint(
            "event_type IN ('created', 'opened', 'paused', 'resumed', "
            "'updated', 'filled', 'cancelled', 'expired')",
            name="vacancy_events_type_check",
        ),
        sa.CheckConstraint(
            "previous_status IS NULL OR previous_status IN "
            f"({_VACANCY_STATUSES})",
            name="vacancy_events_previous_status_check",
        ),
        sa.CheckConstraint(
            f"new_status IN ({_VACANCY_STATUSES})",
            name="vacancy_events_new_status_check",
        ),
        sa.CheckConstraint(
            "actor_type IN ('user', 'system')",
            name="vacancy_events_actor_type_check",
        ),
        sa.CheckConstraint(
            "(actor_type = 'user' AND actor_user_id IS NOT NULL) OR "
            "(actor_type = 'system' AND actor_user_id IS NULL)",
            name="vacancy_events_actor_identity_check",
        ),
        sa.ForeignKeyConstraint(
            ["vacancy_id"],
            ["vacancies.vacancy_id"],
            name="vacancy_events_vacancy_id_fkey",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.user_id"],
            name="vacancy_events_actor_user_id_fkey",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("event_id", name="vacancy_events_pkey"),
    )
    op.create_index(
        "vacancy_events_vacancy_time_idx",
        "vacancy_events",
        ["vacancy_id", "occurred_at", "event_id"],
    )


def downgrade() -> None:
    connection = op.get_bind()
    existing_event = connection.execute(
        sa.text("SELECT event_id FROM vacancy_events LIMIT 1"),
    ).first()
    if existing_event is not None:
        raise RuntimeError(
            "Cannot downgrade while vacancy lifecycle event history exists.",
        )

    op.drop_index(
        "vacancy_events_vacancy_time_idx",
        table_name="vacancy_events",
    )
    op.drop_table("vacancy_events")
