from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    JSON,
    LargeBinary,
    PrimaryKeyConstraint,
    String,
    UniqueConstraint,
    Uuid,
    and_,
    func,
    text,
)
from sqlalchemy.orm import Mapped, foreign, mapped_column, relationship

from app.db.base import Base


class Property(Base):
    __tablename__ = "properties"
    __table_args__ = (
        PrimaryKeyConstraint("property_id", name="properties_pkey"),
        CheckConstraint(
            "length(name) BETWEEN 1 AND 150",
            name="properties_name_check",
        ),
        CheckConstraint(
            "(archived_at IS NULL) = (archived_by_user_id IS NULL)",
            name="properties_archive_check",
        ),
        CheckConstraint(
            "row_version > 0",
            name="properties_version_check",
        ),
        CheckConstraint(
            "length(create_request_hash) = 32",
            name="properties_digest_check",
        ),
        CheckConstraint(
            "name COLLATE \"C\" ~ '[^[:space:]]'",
            name="properties_name_format_check",
        ).ddl_if(dialect="postgresql"),
        CheckConstraint(
            "length(trim(name, char(9, 10, 11, 12, 13, 32))) > 0",
            name="properties_name_format_check",
        ).ddl_if(dialect="sqlite"),
        UniqueConstraint(
            "property_id", "landlord_id", name="properties_id_landlord_key",
        ),
        UniqueConstraint(
            "landlord_id", "client_request_id", name="properties_create_request_key",
        ),
        Index(
            "properties_landlord_archive_idx", "landlord_id", "archived_at", "property_id",
        ),
    )

    property_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer(), "sqlite"),
        Identity(always=True),
        primary_key=True,
    )
    landlord_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "users.user_id", name="properties_landlord_id_fkey", ondelete="RESTRICT",
        ),
    )
    name: Mapped[str] = mapped_column(String(150))
    area_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "areas.area_id", name="properties_area_id_fkey", ondelete="RESTRICT",
        ),
    )
    private_address: Mapped[str | None] = mapped_column(String(255))
    location: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    facility_ids: Mapped[list[int] | None] = mapped_column(JSON(none_as_null=True))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    archived_by_user_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "users.user_id", name="properties_archived_by_fkey", ondelete="RESTRICT",
        ),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(),
    )
    row_version: Mapped[int] = mapped_column(BigInteger, server_default=text("1"))
    client_request_id: Mapped[UUID] = mapped_column(Uuid())
    create_request_hash: Mapped[bytes] = mapped_column(LargeBinary)

    __mapper_args__ = {"version_id_col": row_version}


class PropertyCoverPhoto(Base):
    __tablename__ = "property_cover_photos"
    __table_args__ = (
        ForeignKeyConstraint(
            ["property_id", "landlord_id"], ["properties.property_id", "properties.landlord_id"],
            name="property_cover_photos_owner_fkey", ondelete="RESTRICT",
        ),
        CheckConstraint("content_type IN ('image/jpeg', 'image/png', 'image/webp')", name="property_cover_photos_type_check"),
        CheckConstraint("length(content) BETWEEN 1 AND 2097152", name="property_cover_photos_size_check"),
    )

    property_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    landlord_id: Mapped[int] = mapped_column(BigInteger)
    content_type: Mapped[str] = mapped_column(String(16))
    content: Mapped[bytes] = mapped_column(LargeBinary)


class RentableSpace(Base):
    __tablename__ = "rentable_spaces"
    __table_args__ = (
        PrimaryKeyConstraint("rentable_space_id", name="rentable_spaces_pkey"),
        CheckConstraint("publication_policy IN ('legacy', 'confirmed_opening')", name="rentable_spaces_publication_policy_check"),
        CheckConstraint(
            "length(name) BETWEEN 1 AND 150",
            name="rentable_spaces_name_check",
        ),
        CheckConstraint(
            "kind = 'unit'",
            name="rentable_spaces_kind_check",
        ),
        CheckConstraint(
            "origin IN ('manual', 'legacy_listing')",
            name="rentable_spaces_origin_check",
        ),
        CheckConstraint(
            "(property_id IS NULL AND space_key IS NULL AND "
            "membership_confirmed_at IS NULL AND "
            "membership_confirmed_by_user_id IS NULL AND origin = "
            "'legacy_listing') OR (property_id IS NOT NULL AND space_key IS NOT "
            "NULL AND membership_confirmed_at IS NOT NULL AND "
            "membership_confirmed_by_user_id IS NOT NULL AND "
            "membership_confirmed_by_user_id = landlord_id)",
            name="rentable_spaces_membership_check",
        ),
        CheckConstraint(
            "(client_request_id IS NULL AND create_request_hash IS NULL AND "
            "origin = 'legacy_listing') OR (client_request_id IS NOT NULL AND "
            "create_request_hash IS NOT NULL AND length(create_request_hash) = "
            "32)",
            name="rentable_spaces_request_check",
        ),
        CheckConstraint(
            "(archived_at IS NULL) = (archived_by_user_id IS NULL)",
            name="rentable_spaces_archive_check",
        ),
        CheckConstraint(
            "row_version > 0",
            name="rentable_spaces_version_check",
        ),
        CheckConstraint(
            "space_key IS NULL OR length(space_key) BETWEEN 1 AND 64",
            name="rentable_spaces_space_key_length_check",
        ),
        CheckConstraint(
            "name COLLATE \"C\" ~ '[^[:space:]]'",
            name="rentable_spaces_name_format_check",
        ).ddl_if(dialect="postgresql"),
        CheckConstraint(
            "length(trim(name, char(9, 10, 11, 12, 13, 32))) > 0",
            name="rentable_spaces_name_format_check",
        ).ddl_if(dialect="sqlite"),
        CheckConstraint(
            "space_key IS NULL OR space_key COLLATE \"C\" ~ "
            "'^[a-z0-9]+(-[a-z0-9]+)*$'",
            name="rentable_spaces_space_key_format_check",
        ).ddl_if(dialect="postgresql"),
        CheckConstraint(
            "space_key IS NULL OR (instr(space_key, char(0)) = 0 AND space_key "
            "NOT GLOB '*[^a-z0-9-]*' AND substr(space_key, 1, 1) <> '-' AND "
            "substr(space_key, -1, 1) <> '-' AND instr(space_key, '--') = 0)",
            name="rentable_spaces_space_key_format_check",
        ).ddl_if(dialect="sqlite"),
        ForeignKeyConstraint(
            ["property_id", "landlord_id"],
            ["properties.property_id", "properties.landlord_id"],
            name="rentable_spaces_property_landlord_fkey",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "rentable_space_id", "landlord_id", name="rentable_spaces_id_landlord_key",
        ),
        UniqueConstraint(
            "landlord_id", "client_request_id", name="rentable_spaces_create_request_key",
        ),
        Index(
            "rentable_spaces_property_space_key_idx",
            "property_id",
            "space_key",
            unique=True,
            postgresql_where=text("property_id IS NOT NULL"),
            sqlite_where=text("property_id IS NOT NULL"),
        ),
        Index("rentable_spaces_property_id_idx", "property_id", "rentable_space_id"),
        Index(
            "rentable_spaces_landlord_archive_idx",
            "landlord_id",
            "archived_at",
            "rentable_space_id",
        ),
    )

    rentable_space_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer(), "sqlite"),
        Identity(always=True),
        primary_key=True,
    )
    landlord_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "users.user_id", name="rentable_spaces_landlord_id_fkey", ondelete="RESTRICT",
        ),
    )
    property_id: Mapped[int | None] = mapped_column(BigInteger)
    name: Mapped[str] = mapped_column(String(150))
    space_key: Mapped[str | None] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(32), server_default="unit")
    origin: Mapped[str] = mapped_column(String(24))
    advertisement_defaults: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    publication_policy: Mapped[str] = mapped_column(String(24), server_default="legacy")
    membership_confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
    )
    membership_confirmed_by_user_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "users.user_id", name="rentable_spaces_confirmed_by_fkey", ondelete="RESTRICT",
        ),
    )
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    archived_by_user_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "users.user_id", name="rentable_spaces_archived_by_fkey", ondelete="RESTRICT",
        ),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(),
    )
    row_version: Mapped[int] = mapped_column(BigInteger, server_default=text("1"))
    client_request_id: Mapped[UUID | None] = mapped_column(Uuid())
    create_request_hash: Mapped[bytes | None] = mapped_column(LargeBinary)
    # Assigning a property may set its ID, but cannot change the space owner.
    property: Mapped[Property | None] = relationship(
        primaryjoin=lambda: and_(
            foreign(RentableSpace.property_id) == Property.property_id,
            RentableSpace.landlord_id == Property.landlord_id,
        ),
    )

    __mapper_args__ = {"version_id_col": row_version}
