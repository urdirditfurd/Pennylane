from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field


class LoginRequest(BaseModel):
    email: EmailStr
    password: str
    totp_code: Optional[str] = None


class TotpSetupResponse(BaseModel):
    secret: str
    otpauth_uri: str


class TotpEnableRequest(BaseModel):
    code: str


class ChangePasswordRequest(BaseModel):
    current_password: str
    # bcrypt limite à 72 octets
    new_password: str = Field(min_length=12, max_length=72)


class UserOut(BaseModel):
    id: UUID
    email: EmailStr
    totp_enabled: bool
    organization_id: UUID
    organization_name: str
    must_change_password: bool = False


class VatLineIn(BaseModel):
    rate_bp: int
    base_ht_cents: int
    vat_cents: int


class VatLineOut(VatLineIn):
    id: UUID


class InvoiceUpdate(BaseModel):
    direction: Optional[Literal["charge", "produit"]] = None
    goods_or_services: Optional[Literal["goods", "services"]] = None
    third_party_name: Optional[str] = None
    siren: Optional[str] = None
    siret: Optional[str] = None
    vat_intra: Optional[str] = None
    nature_id: Optional[UUID] = None
    invoice_number: Optional[str] = None
    invoice_date: Optional[date] = None
    payment_date: Optional[date] = None
    payment_method: Optional[str] = None
    currency: Optional[str] = None
    total_ht_cents: Optional[int] = None
    total_tva_cents: Optional[int] = None
    total_ttc_cents: Optional[int] = None
    deduction_coef_milli: Optional[int] = None
    autoliquidation: Optional[bool] = None
    is_immobilisation: Optional[bool] = None
    vat_lines: Optional[list[VatLineIn]] = None
    notes: Optional[str] = None


class ManualInvoiceCreate(BaseModel):
    direction: Literal["charge", "produit"]
    goods_or_services: Literal["goods", "services"]
    third_party_name: str
    siren: Optional[str] = None
    siret: Optional[str] = None
    vat_intra: Optional[str] = None
    nature_id: Optional[UUID] = None
    invoice_number: Optional[str] = None
    invoice_date: date
    payment_date: Optional[date] = None
    payment_method: Optional[str] = None
    currency: str = "EUR"
    vat_lines: list[VatLineIn] = Field(min_length=1)
    deduction_coef_milli: int = 1000
    autoliquidation: bool = False
    is_immobilisation: bool = False
    notes: Optional[str] = None


class InvoiceOut(BaseModel):
    id: UUID
    document_id: Optional[UUID]
    direction: str
    goods_or_services: str
    third_party_id: Optional[UUID]
    third_party_name: Optional[str] = None
    nature_id: Optional[UUID]
    nature_label: Optional[str] = None
    invoice_number: Optional[str]
    invoice_date: Optional[date]
    payment_date: Optional[date]
    payment_method: Optional[str]
    currency: str
    total_ht_cents: int
    total_tva_cents: int
    total_ttc_cents: int
    deduction_coef_milli: int
    autoliquidation: bool
    is_immobilisation: bool
    immobilisation_suggested: bool
    status: str
    locked: bool
    duplicate_suspect: bool
    regularization_needed: bool = False
    field_confidences: dict[str, Any]
    vat_lines: list[VatLineOut]
    notes: Optional[str]
    created_at: datetime
    validated_at: Optional[datetime]
    document_filename: Optional[str] = None


class InvoiceListOut(BaseModel):
    items: list[InvoiceOut]
    totals: dict[str, int]
    count: int


class NatureOut(BaseModel):
    id: UUID
    code: str
    label: str
    default_direction: str
    default_deduction_coef_milli: int
    goods_or_services: str
    is_asset_hint: bool


class VatSettingsOut(BaseModel):
    regime: str
    debit_option: bool
    activity_start: Optional[date]
    franchise_base: bool
    confidence_threshold: float
    asset_threshold_cents: int
    require_manual_validation: bool
    gift_annual_ceiling_cents: int
    declaration_priority: list[str]


class VatSettingsUpdate(BaseModel):
    regime: Optional[Literal[
        "reel_normal_mensuel",
        "reel_normal_trimestriel",
        "reel_simplifie",
    ]] = None
    activity_start: Optional[date] = None
    franchise_base: Optional[bool] = None
    confidence_threshold: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    asset_threshold_cents: Optional[int] = Field(default=None, ge=0)
    require_manual_validation: Optional[bool] = None
    gift_annual_ceiling_cents: Optional[int] = None


class DocumentOut(BaseModel):
    id: UUID
    original_filename: str
    mime_type: str
    sha256: str
    status: str
    source: str
    imported_at: datetime
    invoice_id: Optional[UUID] = None


class UploadResponse(BaseModel):
    documents: list[DocumentOut]
    message: str


class MessageOut(BaseModel):
    message: str
