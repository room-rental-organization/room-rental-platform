"""Persist notification worker health and aggregate processing metrics."""

from alembic import op
import sqlalchemy as sa


revision = "20261201_08"
down_revision = "20261201_07"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "notification_worker_heartbeats",
        sa.Column("worker_id", sa.String(length=128), nullable=False),
        sa.Column(
            "status",
            sa.String(length=12),
            server_default="running",
            nullable=False,
        ),
        sa.Column(
            "started_at",
            sa.DateTime(),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "heartbeat_at",
            sa.DateTime(),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("stopped_at", sa.DateTime(), nullable=True),
        sa.Column(
            "processed_events",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
        sa.Column(
            "notifications_sent",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
        sa.Column(
            "notifications_failed",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
        sa.Column(
            "notifications_recovered",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
        sa.Column("last_error", sa.String(length=64), nullable=True),
        sa.CheckConstraint(
            "status IN ('running', 'stopping', 'stopped')",
            name="notification_worker_heartbeats_status_check",
        ),
        sa.CheckConstraint(
            "processed_events >= 0 AND notifications_sent >= 0 "
            "AND notifications_failed >= 0 AND notifications_recovered >= 0",
            name="notification_worker_heartbeats_metrics_check",
        ),
        sa.PrimaryKeyConstraint(
            "worker_id",
            name="notification_worker_heartbeats_pkey",
        ),
    )
    op.create_index(
        "notification_worker_heartbeats_latest_idx",
        "notification_worker_heartbeats",
        ["heartbeat_at", "status"],
    )


def downgrade() -> None:
    workers = op.get_bind().execute(
        sa.text("SELECT count(*) FROM notification_worker_heartbeats"),
    ).scalar_one()
    if workers:
        raise RuntimeError(
            "Cannot downgrade while notification worker health or metrics "
            "records exist.",
        )
    op.drop_index(
        "notification_worker_heartbeats_latest_idx",
        table_name="notification_worker_heartbeats",
    )
    op.drop_table("notification_worker_heartbeats")
