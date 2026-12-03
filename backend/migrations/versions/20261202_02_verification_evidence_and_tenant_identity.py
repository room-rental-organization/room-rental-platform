"""Extend trust verification for tenant identity and private evidence."""

from alembic import op
import sqlalchemy as sa


revision = "20261202_02"
down_revision = "20261202_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "phone_verified_expires_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )
    op.execute(
        """
        UPDATE users
        SET phone_verified_expires_at = phone_verified_at + INTERVAL '365 days'
        WHERE phone_verified_at IS NOT NULL
        """,
    )
    op.drop_constraint(
        "trust_verification_subject_check",
        "trust_verification_requests",
        type_="check",
    )
    op.drop_constraint(
        "trust_verification_type_check",
        "trust_verification_requests",
        type_="check",
    )
    op.drop_constraint(
        "trust_verification_status_check",
        "trust_verification_requests",
        type_="check",
    )
    op.execute(
        """
        UPDATE trust_verification_requests
        SET verification_type = 'landlord_identity'
        WHERE verification_type = 'identity'
        """,
    )
    op.add_column(
        "trust_verification_requests",
        sa.Column("reviewer_user_id", sa.BigInteger(), nullable=True),
    )
    op.add_column(
        "trust_verification_requests",
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_foreign_key(
        "trust_verification_reviewer_user_id_fkey",
        "trust_verification_requests",
        "users",
        ["reviewer_user_id"],
        ["user_id"],
    )
    op.add_column(
        "trust_verification_history",
        sa.Column(
            "actor_type",
            sa.String(length=16),
            server_default="user",
            nullable=False,
        ),
    )
    op.alter_column(
        "trust_verification_history",
        "actor_user_id",
        existing_type=sa.BigInteger(),
        nullable=True,
    )
    op.create_check_constraint(
        "trust_verification_history_actor_check",
        "trust_verification_history",
        "(actor_type = 'user' AND actor_user_id IS NOT NULL) OR "
        "(actor_type = 'system' AND actor_user_id IS NULL)",
    )
    op.execute(
        """
        UPDATE trust_verification_requests AS request
        SET reviewer_user_id = latest.actor_user_id,
            reviewed_at = latest.created_at
        FROM (
            SELECT DISTINCT ON (request_id)
                request_id, actor_user_id, created_at
            FROM trust_verification_history
            WHERE action IN ('approved', 'rejected', 'information_requested')
            ORDER BY request_id, created_at DESC, history_id DESC
        ) AS latest
        WHERE request.request_id = latest.request_id
        """,
    )
    op.execute(
        """
        UPDATE trust_verification_requests
        SET expires_at = COALESCE(reviewed_at, submitted_at) + INTERVAL '365 days'
        WHERE status = 'approved'
          AND expires_at IS NULL
        """,
    )
    op.execute(
        """
        UPDATE trust_verification_requests
        SET expires_at = submitted_at + INTERVAL '90 days'
        WHERE status IN ('pending', 'needs_information')
          AND expires_at IS NULL
        """,
    )
    op.create_check_constraint(
        "trust_verification_subject_check",
        "trust_verification_requests",
        "(verification_type IN ('tenant_identity', 'landlord_identity') "
        "AND listing_id IS NULL) OR "
        "(verification_type = 'property_authorization' AND listing_id IS NOT NULL)",
    )
    op.create_check_constraint(
        "trust_verification_type_check",
        "trust_verification_requests",
        "verification_type IN "
        "('tenant_identity', 'landlord_identity', 'property_authorization')",
    )
    op.create_check_constraint(
        "trust_verification_status_check",
        "trust_verification_requests",
        "status IN "
        "('pending', 'needs_information', 'approved', 'rejected', 'expired')",
    )
    op.drop_constraint(
        "trust_verification_history_action_check",
        "trust_verification_history",
        type_="check",
    )
    op.create_check_constraint(
        "trust_verification_history_action_check",
        "trust_verification_history",
        "action IN ('submitted', 'resubmitted', 'approved', 'rejected', "
        "'information_requested', 'expired', 'evidence_accessed', "
        "'evidence_purged')",
    )
    op.create_table(
        "trust_verification_evidence",
        sa.Column(
            "evidence_id",
            sa.BigInteger(),
            sa.Identity(always=True),
            nullable=False,
        ),
        sa.Column("request_id", sa.BigInteger(), nullable=False),
        sa.Column("content_type", sa.String(length=32), nullable=False),
        sa.Column("file_size_bytes", sa.Integer(), nullable=False),
        sa.Column("encrypted_content", sa.LargeBinary(), nullable=True),
        sa.Column(
            "uploaded_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("retention_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "content_type IN ('application/pdf', 'image/jpeg', 'image/png')",
            name="trust_verification_evidence_content_type_check",
        ),
        sa.CheckConstraint(
            "file_size_bytes BETWEEN 1 AND 10485760",
            name="trust_verification_evidence_file_size_check",
        ),
        sa.ForeignKeyConstraint(
            ["request_id"],
            ["trust_verification_requests.request_id"],
            name="trust_verification_evidence_request_id_fkey",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "evidence_id",
            name="trust_verification_evidence_pkey",
        ),
    )
    op.create_index(
        "ix_trust_verification_evidence_request_uploaded",
        "trust_verification_evidence",
        ["request_id", "uploaded_at"],
    )


def downgrade() -> None:
    unsupported_data = op.get_bind().execute(
        sa.text(
            """
            SELECT
                EXISTS (SELECT 1 FROM trust_verification_evidence) OR
                EXISTS (
                    SELECT 1
                    FROM trust_verification_history
                    WHERE actor_type = 'system'
                       OR action IN ('expired', 'evidence_accessed',
                                     'evidence_purged')
                ) OR
                EXISTS (
                    SELECT 1
                    FROM trust_verification_requests
                    WHERE verification_type = 'tenant_identity'
                       OR status = 'expired'
                       OR reviewer_user_id IS NOT NULL
                       OR reviewed_at IS NOT NULL
                )
            """,
        ),
    ).scalar_one()
    if unsupported_data:
        raise RuntimeError(
            "Cannot downgrade verification schema while tenant "
            "submissions, review metadata, system history, or evidence "
            "records exist.",
        )

    op.drop_index(
        "ix_trust_verification_evidence_request_uploaded",
        table_name="trust_verification_evidence",
    )
    op.drop_table("trust_verification_evidence")
    op.drop_constraint(
        "trust_verification_history_action_check",
        "trust_verification_history",
        type_="check",
    )
    op.create_check_constraint(
        "trust_verification_history_action_check",
        "trust_verification_history",
        "action IN ('submitted', 'resubmitted', 'approved', 'rejected', "
        "'information_requested')",
    )
    op.drop_constraint(
        "trust_verification_history_actor_check",
        "trust_verification_history",
        type_="check",
    )
    op.alter_column(
        "trust_verification_history",
        "actor_user_id",
        existing_type=sa.BigInteger(),
        nullable=False,
    )
    op.drop_column("trust_verification_history", "actor_type")
    op.drop_constraint(
        "trust_verification_status_check",
        "trust_verification_requests",
        type_="check",
    )
    op.drop_constraint(
        "trust_verification_type_check",
        "trust_verification_requests",
        type_="check",
    )
    op.drop_constraint(
        "trust_verification_subject_check",
        "trust_verification_requests",
        type_="check",
    )
    op.execute(
        "UPDATE trust_verification_requests "
        "SET verification_type = 'identity' "
        "WHERE verification_type IN ('tenant_identity', 'landlord_identity')",
    )
    op.execute(
        "UPDATE trust_verification_requests "
        "SET status = 'approved' WHERE status = 'expired'",
    )
    op.drop_constraint(
        "trust_verification_reviewer_user_id_fkey",
        "trust_verification_requests",
        type_="foreignkey",
    )
    op.drop_column("trust_verification_requests", "reviewed_at")
    op.drop_column("trust_verification_requests", "reviewer_user_id")
    op.create_check_constraint(
        "trust_verification_subject_check",
        "trust_verification_requests",
        "(verification_type = 'identity' AND listing_id IS NULL) OR "
        "(verification_type = 'property_authorization' AND listing_id IS NOT NULL)",
    )
    op.create_check_constraint(
        "trust_verification_type_check",
        "trust_verification_requests",
        "verification_type IN ('identity', 'property_authorization')",
    )
    op.create_check_constraint(
        "trust_verification_status_check",
        "trust_verification_requests",
        "status IN ('pending', 'needs_information', 'approved', 'rejected')",
    )
    op.drop_column("users", "phone_verified_expires_at")
