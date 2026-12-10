import enum
import uuid
from datetime import date, datetime
from typing import Any, Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base


class Direction(str, enum.Enum):
    charge = "charge"
    produit = "produit"


class GoodsOrServices(str, enum.Enum):
    goods = "goods"
    services = "services"


class DocumentSource(str, enum.Enum):
    photo = "photo"
    upload = "upload"
    email = "email"
    manual = "manual"
    seed = "seed"


class DocumentStatus(str, enum.Enum):
    uploaded = "uploaded"
    processing = "processing"
    ready = "ready"
    failed = "failed"


class InvoiceStatus(str, enum.Enum):
    processing = "processing"
    to_review = "to_review"
    validated = "validated"
    declared = "declared"


class VatRegime(str, enum.Enum):
    reel_normal_mensuel = "reel_normal_mensuel"
    reel_normal_trimestriel = "reel_normal_trimestriel"
    reel_simplifie = "reel_simplifie"


def _uuid() -> uuid.UUID:
    return uuid.uuid4()


class Organization(Base):
    __tablename__ = "organizations"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    siren: Mapped[Optional[str]] = mapped_column(String(9))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    users: Mapped[list["User"]] = relationship(back_populates="organization")
    invoices: Mapped[list["Invoice"]] = relationship(back_populates="organization")


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False, index=True
    )
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    totp_secret: Mapped[Optional[str]] = mapped_column(String(64))
    totp_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    role: Mapped[str] = mapped_column(String(32), default="owner")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    organization: Mapped["Organization"] = relationship(back_populates="users")
    sessions: Mapped[list["Session"]] = relationship(back_populates="user")


class Session(Base):
    __tablename__ = "sessions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    user: Mapped["User"] = relationship(back_populates="sessions")


class Nature(Base):
    __tablename__ = "natures"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    default_direction: Mapped[Direction] = mapped_column(Enum(Direction), nullable=False)
    default_deduction_coef_milli: Mapped[int] = mapped_column(Integer, default=1000)
    goods_or_services: Mapped[GoodsOrServices] = mapped_column(
        Enum(GoodsOrServices), nullable=False
    )
    is_asset_hint: Mapped[bool] = mapped_column(Boolean, default=False)
    alert_review: Mapped[bool] = mapped_column(Boolean, default=False)
    accounting_account: Mapped[Optional[str]] = mapped_column(String(32))

    __table_args__ = (
        UniqueConstraint("organization_id", "code", name="uq_nature_org_code"),
    )


class ThirdParty(Base):
    __tablename__ = "third_parties"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    siren: Mapped[Optional[str]] = mapped_column(String(9))
    siret: Mapped[Optional[str]] = mapped_column(String(14))
    vat_intra: Mapped[Optional[str]] = mapped_column(String(32))
    default_nature_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("natures.id")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False, index=True
    )
    storage_path: Mapped[str] = mapped_column(String(512), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(512), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    source: Mapped[DocumentSource] = mapped_column(Enum(DocumentSource), nullable=False)
    status: Mapped[DocumentStatus] = mapped_column(
        Enum(DocumentStatus), default=DocumentStatus.uploaded
    )
    imported_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    invoice: Mapped[Optional["Invoice"]] = relationship(back_populates="document")


class Invoice(Base):
    __tablename__ = "invoices"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False, index=True
    )
    document_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id")
    )
    direction: Mapped[Direction] = mapped_column(Enum(Direction), nullable=False)
    goods_or_services: Mapped[GoodsOrServices] = mapped_column(
        Enum(GoodsOrServices), nullable=False
    )
    third_party_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("third_parties.id")
    )
    nature_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("natures.id")
    )
    invoice_number: Mapped[Optional[str]] = mapped_column(String(128))
    invoice_date: Mapped[Optional[date]] = mapped_column(Date)
    payment_date: Mapped[Optional[date]] = mapped_column(Date)
    payment_method: Mapped[Optional[str]] = mapped_column(String(64))
    currency: Mapped[str] = mapped_column(String(3), default="EUR")
    total_ht_cents: Mapped[int] = mapped_column(BigInteger, default=0)
    total_tva_cents: Mapped[int] = mapped_column(BigInteger, default=0)
    total_ttc_cents: Mapped[int] = mapped_column(BigInteger, default=0)
    deduction_coef_milli: Mapped[int] = mapped_column(Integer, default=1000)
    autoliquidation: Mapped[bool] = mapped_column(Boolean, default=False)
    is_immobilisation: Mapped[bool] = mapped_column(Boolean, default=False)
    immobilisation_suggested: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[InvoiceStatus] = mapped_column(
        Enum(InvoiceStatus), default=InvoiceStatus.to_review, index=True
    )
    locked: Mapped[bool] = mapped_column(Boolean, default=False)
    vat_return_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("vat_returns.id"), index=True
    )
    regularization_needed: Mapped[bool] = mapped_column(Boolean, default=False)
    duplicate_suspect: Mapped[bool] = mapped_column(Boolean, default=False)
    field_confidences: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    extraction_payload: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB)
    notes: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    validated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    organization: Mapped["Organization"] = relationship(back_populates="invoices")
    document: Mapped[Optional["Document"]] = relationship(back_populates="invoice")
    third_party: Mapped[Optional["ThirdParty"]] = relationship()
    nature: Mapped[Optional["Nature"]] = relationship()
    vat_lines: Mapped[list["InvoiceVatLine"]] = relationship(
        back_populates="invoice", cascade="all, delete-orphan"
    )


class InvoiceVatLine(Base):
    __tablename__ = "invoice_vat_lines"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    invoice_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("invoices.id", ondelete="CASCADE"),
        nullable=False, index=True
    )
    rate_bp: Mapped[int] = mapped_column(Integer, nullable=False)
    base_ht_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    vat_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)

    invoice: Mapped["Invoice"] = relationship(back_populates="vat_lines")


class ExtractionJob(Base):
    __tablename__ = "extraction_jobs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False, index=True
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id"), nullable=False
    )
    invoice_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("invoices.id")
    )
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="queued")
    error_message: Mapped[Optional[str]] = mapped_column(Text)
    input_bytes: Mapped[Optional[int]] = mapped_column(Integer)
    output_tokens: Mapped[Optional[int]] = mapped_column(Integer)
    input_tokens: Mapped[Optional[int]] = mapped_column(Integer)
    estimated_cost_usd_micros: Mapped[Optional[int]] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class VatSettings(Base):
    __tablename__ = "vat_settings"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), unique=True, nullable=False
    )
    regime: Mapped[VatRegime] = mapped_column(
        Enum(VatRegime), default=VatRegime.reel_normal_mensuel
    )
    debit_option: Mapped[bool] = mapped_column(Boolean, default=False)
    activity_start: Mapped[Optional[date]] = mapped_column(Date)
    franchise_base: Mapped[bool] = mapped_column(Boolean, default=False)
    confidence_threshold: Mapped[float] = mapped_column(Float, default=0.85)
    asset_threshold_cents: Mapped[int] = mapped_column(Integer, default=50_000)
    require_manual_validation: Mapped[bool] = mapped_column(Boolean, default=True)
    gift_annual_ceiling_cents: Mapped[int] = mapped_column(Integer, default=7300)


class VatReturnStatus(str, enum.Enum):
    draft = "draft"
    declared = "declared"


class VatReturn(Base):
    __tablename__ = "vat_returns"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False, index=True
    )
    period_label: Mapped[str] = mapped_column(String(32), nullable=False)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    regime: Mapped[VatRegime] = mapped_column(Enum(VatRegime), nullable=False)
    status: Mapped[VatReturnStatus] = mapped_column(
        Enum(VatReturnStatus), default=VatReturnStatus.draft
    )
    carried_credit_cents: Mapped[int] = mapped_column(BigInteger, default=0)
    net_cents: Mapped[int] = mapped_column(BigInteger, default=0)
    snapshot: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB)
    declared_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (
        UniqueConstraint(
            "organization_id", "period_label", name="uq_vat_return_org_period"
        ),
    )


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False, index=True
    )
    actor_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True))
    entity: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    before: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB)
    after: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
