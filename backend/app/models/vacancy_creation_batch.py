from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    JSON, BigInteger, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint,
    Index, LargeBinary, PrimaryKeyConstraint, SmallInteger, Uuid, func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class VacancyCreationBatchReceipt(Base):
    """Append-only evidence of the creation transaction, independent of vacancy state."""

    __tablename__ = "vacancy_creation_batch_receipts"
    __table_args__ = (
        PrimaryKeyConstraint("landlord_id", "client_request_id", name="vacancy_creation_batch_receipts_pkey"),
        ForeignKeyConstraint(
            ["property_id", "landlord_id"], ["properties.property_id", "properties.landlord_id"],
            name="vacancy_creation_batch_receipts_property_owner_fkey", ondelete="RESTRICT",
        ),
        CheckConstraint("length(request_digest) = 32", name="vacancy_creation_batch_receipts_digest_check"),
        CheckConstraint("digest_version > 0", name="vacancy_creation_batch_receipts_version_check"),
        CheckConstraint(
            "CASE WHEN jsonb_typeof(result) = 'array' THEN jsonb_array_length(result) ELSE 0 END BETWEEN 1 AND 10",
            name="vacancy_creation_batch_receipts_result_check",
        ).ddl_if(dialect="postgresql"),
        CheckConstraint(
            "CASE WHEN json_valid(result) THEN CASE WHEN json_type(result) = 'array' "
            "THEN json_array_length(result) ELSE 0 END ELSE 0 END BETWEEN 1 AND 10",
            name="vacancy_creation_batch_receipts_result_check",
        ).ddl_if(dialect="sqlite"),
        Index("vacancy_creation_batch_receipts_property_owner_idx", "property_id", "landlord_id"),
    )

    landlord_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.user_id", name="vacancy_creation_batch_receipts_landlord_fkey", ondelete="RESTRICT"),
        nullable=False,
    )
    client_request_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    property_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    request_digest: Mapped[bytes] = mapped_column(LargeBinary(32), nullable=False)
    digest_version: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    result: Mapped[list[dict[str, int | str]]] = mapped_column(
        JSON(none_as_null=True).with_variant(JSONB(none_as_null=True), "postgresql"), nullable=False,
    )
