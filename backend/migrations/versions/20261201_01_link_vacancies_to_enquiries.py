"""Link enquiries to vacancies and preserve closure history."""

from alembic import op
import sqlalchemy as sa


revision = "20261201_01"
down_revision = "20261124_26"
branch_labels = None
depends_on = None


_ID_TYPE = sa.Integer().with_variant(sa.BigInteger(), "postgresql")
_CONTACT_REQUEST_STATUSES = (
    "'pending', 'approved', 'rejected', 'cancelled', 'closed'"
)


def upgrade() -> None:
    with op.batch_alter_table("vacancies") as batch_op:
        batch_op.create_unique_constraint(
            "vacancies_vacancy_listing_key",
            ["vacancy_id", "listing_id"],
        )

    with op.batch_alter_table("contact_requests") as batch_op:
        batch_op.add_column(sa.Column("vacancy_id", _ID_TYPE, nullable=True))
        batch_op.add_column(
            sa.Column("closure_reason", sa.String(length=500), nullable=True),
        )
        batch_op.add_column(
            sa.Column("closed_at", sa.DateTime(), nullable=True),
        )
        batch_op.drop_constraint(
            "contact_requests_status_check",
            type_="check",
        )
        batch_op.create_check_constraint(
            "contact_requests_status_check",
            f"status IN ({_CONTACT_REQUEST_STATUSES})",
        )
        batch_op.create_check_constraint(
            "contact_requests_closed_details_check",
            "(status = 'closed' AND closed_at IS NOT NULL "
            "AND closure_reason IS NOT NULL) OR status != 'closed'",
        )
        batch_op.create_foreign_key(
            "contact_requests_vacancy_listing_fkey",
            "vacancies",
            ["vacancy_id", "listing_id"],
            ["vacancy_id", "listing_id"],
        )

    with op.batch_alter_table("leads") as batch_op:
        batch_op.add_column(sa.Column("vacancy_id", _ID_TYPE, nullable=True))
        batch_op.create_foreign_key(
            "leads_vacancy_listing_fkey",
            "vacancies",
            ["vacancy_id", "listing_id"],
            ["vacancy_id", "listing_id"],
        )

    with op.batch_alter_table("occupancies") as batch_op:
        batch_op.drop_constraint(
            "occupancies_vacancy_id_fkey",
            type_="foreignkey",
        )
        batch_op.create_foreign_key(
            "occupancies_vacancy_listing_fkey",
            "vacancies",
            ["vacancy_id", "listing_id"],
            ["vacancy_id", "listing_id"],
        )

    op.create_index(
        "contact_requests_vacancy_status_idx",
        "contact_requests",
        ["vacancy_id", "status", "requested_at", "request_id"],
    )
    op.create_index(
        "leads_vacancy_stage_idx",
        "leads",
        ["vacancy_id", "stage", "lead_id"],
    )
    op.create_table(
        "contact_request_history",
        sa.Column(
            "history_id",
            _ID_TYPE,
            sa.Identity(always=True),
            nullable=False,
        ),
        sa.Column("request_id", _ID_TYPE, nullable=False),
        sa.Column("from_status", sa.String(length=16), nullable=True),
        sa.Column("to_status", sa.String(length=16), nullable=False),
        sa.Column("actor_user_id", _ID_TYPE, nullable=True),
        sa.Column(
            "changed_at",
            sa.DateTime(),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("reason", sa.String(length=500), nullable=True),
        sa.CheckConstraint(
            "from_status IS NULL OR from_status IN "
            f"({_CONTACT_REQUEST_STATUSES})",
            name="contact_request_history_from_status_check",
        ),
        sa.CheckConstraint(
            f"to_status IN ({_CONTACT_REQUEST_STATUSES})",
            name="contact_request_history_to_status_check",
        ),
        sa.ForeignKeyConstraint(
            ["request_id"],
            ["contact_requests.request_id"],
            name="contact_request_history_request_id_fkey",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.user_id"],
            name="contact_request_history_actor_user_id_fkey",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint(
            "history_id",
            name="contact_request_history_pkey",
        ),
    )
    op.create_index(
        "contact_request_history_request_changed_idx",
        "contact_request_history",
        ["request_id", "changed_at", "history_id"],
    )


def downgrade() -> None:
    connection = op.get_bind()
    linked_enquiry = connection.execute(
        sa.text(
            "SELECT request_id FROM contact_requests "
            "WHERE vacancy_id IS NOT NULL OR status = 'closed' LIMIT 1",
        ),
    ).first()
    linked_lead = connection.execute(
        sa.text("SELECT lead_id FROM leads WHERE vacancy_id IS NOT NULL LIMIT 1"),
    ).first()
    history_exists = connection.execute(
        sa.text("SELECT history_id FROM contact_request_history LIMIT 1"),
    ).first()
    if linked_enquiry or linked_lead or history_exists:
        raise RuntimeError(
            "Cannot downgrade vacancy-enquiry linkage while linked enquiries, "
            "closed requests, or enquiry history exist.",
        )

    op.drop_index(
        "contact_request_history_request_changed_idx",
        table_name="contact_request_history",
    )
    op.drop_table("contact_request_history")
    op.drop_index("leads_vacancy_stage_idx", table_name="leads")
    op.drop_index(
        "contact_requests_vacancy_status_idx",
        table_name="contact_requests",
    )

    with op.batch_alter_table("occupancies") as batch_op:
        batch_op.drop_constraint(
            "occupancies_vacancy_listing_fkey",
            type_="foreignkey",
        )
        batch_op.create_foreign_key(
            "occupancies_vacancy_id_fkey",
            "vacancies",
            ["vacancy_id"],
            ["vacancy_id"],
        )

    with op.batch_alter_table("leads") as batch_op:
        batch_op.drop_constraint(
            "leads_vacancy_listing_fkey",
            type_="foreignkey",
        )
        batch_op.drop_column("vacancy_id")

    with op.batch_alter_table("contact_requests") as batch_op:
        batch_op.drop_constraint(
            "contact_requests_vacancy_listing_fkey",
            type_="foreignkey",
        )
        batch_op.drop_constraint(
            "contact_requests_closed_details_check",
            type_="check",
        )
        batch_op.drop_constraint(
            "contact_requests_status_check",
            type_="check",
        )
        batch_op.create_check_constraint(
            "contact_requests_status_check",
            "status IN ('pending', 'approved', 'rejected', 'cancelled')",
        )
        batch_op.drop_column("closed_at")
        batch_op.drop_column("closure_reason")
        batch_op.drop_column("vacancy_id")

    with op.batch_alter_table("vacancies") as batch_op:
        batch_op.drop_constraint(
            "vacancies_vacancy_listing_key",
            type_="unique",
        )
