"""Add landlord properties and independently identifiable rentable spaces.

PostgreSQL applies a nullable column, unique key and validated foreign key
to listings. This takes a strong table lock and can scan existing rows.
Rehearse on representative PostgreSQL and schedule the DDL within the
deployment's lock/statement timeout and maintenance plan.
"""

from alembic import op
import sqlalchemy as sa


revision = "20261207_01"
down_revision = "20261203_04"
branch_labels = None
depends_on = None


_IDENTITY_TYPE = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def _name_format_check(table: str) -> sa.CheckConstraint:
    if op.get_context().dialect.name == "sqlite":
        sql = "length(trim(name, char(9, 10, 11, 12, 13, 32))) > 0"
    else:
        sql = "name COLLATE \"C\" ~ '[^[:space:]]'"
    return sa.CheckConstraint(sql, name=f"{table}_name_format_check")


def _space_key_format_check(table: str) -> sa.CheckConstraint:
    if op.get_context().dialect.name == "sqlite":
        sql = (
            "space_key IS NULL OR (instr(space_key, char(0)) = 0 AND space_key "
            "NOT GLOB '*[^a-z0-9-]*' AND substr(space_key, 1, 1) <> '-' AND "
            "substr(space_key, -1, 1) <> '-' AND instr(space_key, '--') = 0)"
        )
    else:
        sql = (
            "space_key IS NULL OR space_key COLLATE \"C\" ~ "
            "'^[a-z0-9]+(-[a-z0-9]+)*$'"
        )
    return sa.CheckConstraint(sql, name=f"{table}_space_key_format_check")


def _require_sqlite_batch_connection() -> None:
    # SQLite rebuilds listings in batch mode. Enforcing incoming FKs during
    # the drop/rename can cascade into child records.
    if op.get_context().dialect.name == "sqlite":
        if op.get_bind().exec_driver_sql("PRAGMA foreign_keys").scalar_one():
            raise RuntimeError(
                "Disable SQLite foreign_keys before the inventory batch migration. "
                "Re-enable it and run foreign_key_check after the transaction.",
            )


def upgrade() -> None:
    _require_sqlite_batch_connection()
    op.create_table(
        "properties",
        sa.Column("property_id", _IDENTITY_TYPE, sa.Identity(always=True)),
        sa.Column("landlord_id", sa.BigInteger(), nullable=False),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("area_id", sa.BigInteger()),
        sa.Column("private_address", sa.String(255)),
        sa.Column("archived_at", sa.DateTime(timezone=True)),
        sa.Column("archived_by_user_id", sa.BigInteger()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(),
        ),
        sa.Column("row_version", sa.BigInteger(), nullable=False, server_default=sa.text("1")),
        sa.Column("client_request_id", sa.Uuid(), nullable=False),
        sa.Column("create_request_hash", sa.LargeBinary(), nullable=False),
        sa.PrimaryKeyConstraint("property_id", name="properties_pkey"),
        sa.ForeignKeyConstraint(
            ["landlord_id"], ["users.user_id"],
            name="properties_landlord_id_fkey", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["area_id"], ["areas.area_id"],
            name="properties_area_id_fkey", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["archived_by_user_id"], ["users.user_id"],
            name="properties_archived_by_fkey", ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("property_id", "landlord_id", name="properties_id_landlord_key"),
        sa.UniqueConstraint("landlord_id", "client_request_id", name="properties_create_request_key"),
        sa.CheckConstraint(
            "length(name) BETWEEN 1 AND 150",
            name="properties_name_check",
        ),
        sa.CheckConstraint(
            "(archived_at IS NULL) = (archived_by_user_id IS NULL)",
            name="properties_archive_check",
        ),
        sa.CheckConstraint(
            "row_version > 0",
            name="properties_version_check",
        ),
        sa.CheckConstraint(
            "length(create_request_hash) = 32",
            name="properties_digest_check",
        ),
        _name_format_check("properties"),
    )
    op.create_index(
        "properties_landlord_archive_idx", "properties", ["landlord_id", "archived_at", "property_id"],
    )

    op.create_table(
        "rentable_spaces",
        sa.Column("rentable_space_id", _IDENTITY_TYPE, sa.Identity(always=True)),
        sa.Column("landlord_id", sa.BigInteger(), nullable=False),
        sa.Column("property_id", sa.BigInteger()),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("space_key", sa.String(64)),
        sa.Column("kind", sa.String(32), nullable=False, server_default="unit"),
        sa.Column("origin", sa.String(24), nullable=False),
        sa.Column("membership_confirmed_at", sa.DateTime(timezone=True)),
        sa.Column("membership_confirmed_by_user_id", sa.BigInteger()),
        sa.Column("archived_at", sa.DateTime(timezone=True)),
        sa.Column("archived_by_user_id", sa.BigInteger()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(),
        ),
        sa.Column("row_version", sa.BigInteger(), nullable=False, server_default=sa.text("1")),
        sa.Column("client_request_id", sa.Uuid()),
        sa.Column("create_request_hash", sa.LargeBinary()),
        sa.PrimaryKeyConstraint("rentable_space_id", name="rentable_spaces_pkey"),
        sa.ForeignKeyConstraint(
            ["landlord_id"], ["users.user_id"],
            name="rentable_spaces_landlord_id_fkey", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["property_id", "landlord_id"], ["properties.property_id", "properties.landlord_id"],
            name="rentable_spaces_property_landlord_fkey", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["membership_confirmed_by_user_id"], ["users.user_id"],
            name="rentable_spaces_confirmed_by_fkey", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["archived_by_user_id"], ["users.user_id"],
            name="rentable_spaces_archived_by_fkey", ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "rentable_space_id", "landlord_id", name="rentable_spaces_id_landlord_key",
        ),
        sa.UniqueConstraint(
            "landlord_id", "client_request_id", name="rentable_spaces_create_request_key",
        ),
        sa.CheckConstraint(
            "length(name) BETWEEN 1 AND 150",
            name="rentable_spaces_name_check",
        ),
        sa.CheckConstraint(
            "kind = 'unit'",
            name="rentable_spaces_kind_check",
        ),
        sa.CheckConstraint(
            "origin IN ('manual', 'legacy_listing')",
            name="rentable_spaces_origin_check",
        ),
        sa.CheckConstraint(
            "(property_id IS NULL AND space_key IS NULL AND "
            "membership_confirmed_at IS NULL AND "
            "membership_confirmed_by_user_id IS NULL AND origin = "
            "'legacy_listing') OR (property_id IS NOT NULL AND space_key IS NOT "
            "NULL AND membership_confirmed_at IS NOT NULL AND "
            "membership_confirmed_by_user_id IS NOT NULL AND "
            "membership_confirmed_by_user_id = landlord_id)",
            name="rentable_spaces_membership_check",
        ),
        sa.CheckConstraint(
            "(client_request_id IS NULL AND create_request_hash IS NULL AND "
            "origin = 'legacy_listing') OR (client_request_id IS NOT NULL AND "
            "create_request_hash IS NOT NULL AND length(create_request_hash) = "
            "32)",
            name="rentable_spaces_request_check",
        ),
        sa.CheckConstraint(
            "(archived_at IS NULL) = (archived_by_user_id IS NULL)",
            name="rentable_spaces_archive_check",
        ),
        sa.CheckConstraint(
            "row_version > 0",
            name="rentable_spaces_version_check",
        ),
        sa.CheckConstraint(
            "space_key IS NULL OR length(space_key) BETWEEN 1 AND 64",
            name="rentable_spaces_space_key_length_check",
        ),
        _name_format_check("rentable_spaces"),
        _space_key_format_check("rentable_spaces"),
    )
    op.create_index(
        "rentable_spaces_property_space_key_idx",
        "rentable_spaces",
        ["property_id", "space_key"],
        unique=True,
        postgresql_where=sa.text("property_id IS NOT NULL"),
        sqlite_where=sa.text("property_id IS NOT NULL"),
    )
    op.create_index(
        "rentable_spaces_property_id_idx", "rentable_spaces", ["property_id", "rentable_space_id"],
    )
    op.create_index(
        "rentable_spaces_landlord_archive_idx",
        "rentable_spaces",
        ["landlord_id", "archived_at", "rentable_space_id"],
    )

    with op.batch_alter_table("listings") as batch_op:
        batch_op.add_column(sa.Column("rentable_space_id", sa.BigInteger(), nullable=True))
        batch_op.create_unique_constraint("listings_rentable_space_key", ["rentable_space_id"])
        batch_op.create_foreign_key(
            "listings_rentable_space_landlord_fkey",
            "rentable_spaces",
            ["rentable_space_id", "landlord_id"],
            ["rentable_space_id", "landlord_id"],
            ondelete="RESTRICT",
        )


def downgrade() -> None:
    _require_sqlite_batch_connection()
    connection = op.get_bind()
    if connection.dialect.name == "postgresql":
        connection.exec_driver_sql(
            "LOCK TABLE listings, rentable_spaces, properties IN ACCESS EXCLUSIVE MODE",
        )
    has_inventory = connection.execute(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM properties) OR "
            "EXISTS (SELECT 1 FROM rentable_spaces) OR "
            "EXISTS (SELECT 1 FROM listings WHERE rentable_space_id IS NOT NULL)",
        ),
    ).scalar_one()
    if has_inventory:
        raise RuntimeError("Cannot downgrade inventory foundation while inventory records exist.")

    with op.batch_alter_table("listings") as batch_op:
        batch_op.drop_constraint("listings_rentable_space_landlord_fkey", type_="foreignkey")
        batch_op.drop_constraint("listings_rentable_space_key", type_="unique")
        batch_op.drop_column("rentable_space_id")
    op.drop_table("rentable_spaces")
    op.drop_table("properties")
