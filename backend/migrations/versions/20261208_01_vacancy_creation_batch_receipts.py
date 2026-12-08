"""Store historical receipts for atomic vacancy creation batches."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision = "20261208_01"
down_revision = "20261207_02"
branch_labels = None
depends_on = None

_TABLE = "vacancy_creation_batch_receipts"


def upgrade() -> None:
    if op.get_context().dialect.name == "sqlite":
        bounds = (
            "CASE WHEN json_valid(result) THEN CASE WHEN json_type(result) = 'array' "
            "THEN json_array_length(result) ELSE 0 END ELSE 0 END BETWEEN 1 AND 10"
        )
    else:
        bounds = "CASE WHEN jsonb_typeof(result) = 'array' THEN jsonb_array_length(result) ELSE 0 END BETWEEN 1 AND 10"
    op.create_table(
        _TABLE,
        sa.Column("landlord_id", sa.BigInteger(), nullable=False),
        sa.Column("client_request_id", sa.Uuid(), nullable=False),
        sa.Column("property_id", sa.BigInteger(), nullable=False),
        sa.Column("request_digest", sa.LargeBinary(32), nullable=False),
        sa.Column("digest_version", sa.SmallInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("result", sa.JSON(none_as_null=True).with_variant(JSONB(none_as_null=True), "postgresql"), nullable=False),
        sa.PrimaryKeyConstraint("landlord_id", "client_request_id", name="vacancy_creation_batch_receipts_pkey"),
        sa.ForeignKeyConstraint(
            ["landlord_id"], ["users.user_id"], name="vacancy_creation_batch_receipts_landlord_fkey", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["property_id", "landlord_id"], ["properties.property_id", "properties.landlord_id"],
            name="vacancy_creation_batch_receipts_property_owner_fkey", ondelete="RESTRICT",
        ),
        sa.CheckConstraint("length(request_digest) = 32", name="vacancy_creation_batch_receipts_digest_check"),
        sa.CheckConstraint("digest_version > 0", name="vacancy_creation_batch_receipts_version_check"),
        sa.CheckConstraint(bounds, name="vacancy_creation_batch_receipts_result_check"),
    )
    op.create_index("vacancy_creation_batch_receipts_property_owner_idx", _TABLE, ["property_id", "landlord_id"])
    if op.get_context().dialect.name == "postgresql":
        op.execute(
            "CREATE FUNCTION prevent_vacancy_creation_batch_receipt_update() RETURNS trigger "
            "LANGUAGE plpgsql AS $$ BEGIN "
            "RAISE EXCEPTION 'Vacancy creation batch receipts are immutable' USING ERRCODE = '23514'; "
            "END; $$"
        )
        op.execute(
            "CREATE TRIGGER vacancy_creation_batch_receipts_immutable BEFORE UPDATE ON vacancy_creation_batch_receipts "
            "FOR EACH ROW EXECUTE FUNCTION prevent_vacancy_creation_batch_receipt_update()"
        )
    elif op.get_context().dialect.name == "sqlite":
        op.execute(
            "CREATE TRIGGER vacancy_creation_batch_receipts_immutable BEFORE UPDATE ON vacancy_creation_batch_receipts "
            "BEGIN SELECT RAISE(ABORT, 'Vacancy creation batch receipts are immutable'); END"
        )


def downgrade() -> None:
    context = op.get_context()
    if context.as_sql:
        raise RuntimeError("The receipt downgrade requires a live emptiness check.")
    bind = op.get_bind()
    if context.dialect.name == "postgresql":
        bind.exec_driver_sql("LOCK TABLE vacancy_creation_batch_receipts IN ACCESS EXCLUSIVE MODE")
    elif context.dialect.name == "sqlite" and not bind.connection.driver_connection.in_transaction:
        bind.exec_driver_sql("BEGIN IMMEDIATE")
    if bind.exec_driver_sql("SELECT 1 FROM vacancy_creation_batch_receipts LIMIT 1").first() is not None:
        raise RuntimeError("Cannot downgrade while vacancy creation batch receipts exist.")
    op.drop_table(_TABLE)
    if context.dialect.name == "postgresql":
        op.execute("DROP FUNCTION prevent_vacancy_creation_batch_receipt_update()")
