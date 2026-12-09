"""Moteur de déclaration CA3 — calcul pur, testable sans base de données."""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Literal

from app.services.period_rules import (
    Period,
    invoice_attribution_date,
    load_period_rules,
)
from app.services.vat_math import VatLineCents, apply_deduction, net_vat_due


@dataclass
class InvoiceInput:
    id: uuid.UUID
    direction: Literal["charge", "produit"]
    goods_or_services: Literal["goods", "services"]
    invoice_date: date | None
    payment_date: date | None
    vat_lines: list[VatLineCents]
    deduction_coef_milli: int = 1000
    is_immobilisation: bool = False
    autoliquidation: bool = False
    third_party_name: str | None = None
    invoice_number: str | None = None
    document_id: uuid.UUID | None = None
    status: str = "validated"


@dataclass
class LineContribution:
    invoice_id: uuid.UUID
    amount_cents: int
    third_party_name: str | None = None
    invoice_number: str | None = None
    document_id: str | None = None


@dataclass
class Ca3LineResult:
    code: str
    form_line: str
    label: str
    kind: str
    rate_bp: int | None
    amount_cents: int
    invoice_ids: list[str] = field(default_factory=list)
    contributions: list[LineContribution] = field(default_factory=list)


@dataclass
class VatReturnResult:
    organization_id: uuid.UUID
    period_label: str
    period_start: date
    period_end: date
    regime: str
    form_year: int
    franchise_base: bool
    carried_credit_cents: int
    collected_by_rate: dict[int, dict[str, int]]
    deductible_assets_cents: int
    deductible_other_cents: int
    collected_total_cents: int
    net_cents: int
    lines: list[Ca3LineResult]
    invoice_ids: list[str]
    to_review_count: int
    line_numbers_warning: str
    disclaimer: str
    alerts: list[str] = field(default_factory=list)

    def to_snapshot(self) -> dict[str, Any]:
        data = asdict(self)
        data["organization_id"] = str(self.organization_id)
        data["period_start"] = self.period_start.isoformat()
        data["period_end"] = self.period_end.isoformat()
        for line in data["lines"]:
            for c in line["contributions"]:
                c["invoice_id"] = str(c["invoice_id"])
        return data


def load_ca3_config(year: int, config_path: Path | None = None) -> dict[str, Any]:
    candidates: list[Path] = []
    if config_path:
        candidates.append(config_path / "ca3" / f"{year}.json")
    candidates.extend(
        [
            Path("/app/config/ca3") / f"{year}.json",
            Path(__file__).resolve().parents[3] / "config" / "ca3" / f"{year}.json",
        ]
    )
    for path in candidates:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    raise FileNotFoundError(f"Config CA3 manquante pour {year}")


def compute_vat_return(
    organization_id: uuid.UUID,
    period: Period,
    invoices: list[InvoiceInput],
    *,
    regime: str = "reel_normal_mensuel",
    debit_option: bool = False,
    franchise_base: bool = False,
    carried_credit_cents: int = 0,
    to_review_count: int = 0,
    ca3_config: dict[str, Any] | None = None,
    period_rules: dict[str, Any] | None = None,
) -> VatReturnResult:
    """
    Calcule la déclaration pour une période.
    Ne prend en compte que les factures au statut « validated ».
    """
    rules = period_rules or load_period_rules()
    year = period.end.year
    config = ca3_config or load_ca3_config(year)

    validated = [i for i in invoices if i.status == "validated"]
    in_period: list[InvoiceInput] = []
    missing_attribution = 0
    for inv in validated:
        attr = invoice_attribution_date(
            inv, debit_option=debit_option, rules=rules
        )
        if attr is None:
            missing_attribution += 1
            continue
        if period.contains(attr):
            in_period.append(inv)

    collected_by_rate: dict[int, dict[str, int]] = {}
    # rate -> list of (invoice_id, base, vat) for traceability
    collected_contrib: dict[int, list[tuple[InvoiceInput, VatLineCents]]] = {}
    deductible_assets = 0
    deductible_other = 0
    asset_contrib: list[LineContribution] = []
    other_contrib: list[LineContribution] = []
    alerts: list[str] = []

    if to_review_count > 0:
        alerts.append(
            f"{to_review_count} pièce(s) « À vérifier » sur la période — "
            "elles ne sont pas incluses dans le calcul."
        )
    if missing_attribution > 0:
        alerts.append(
            f"{missing_attribution} facture(s) validée(s) sans date de "
            "rattachement (date facture ou paiement manquante) — non incluses."
        )
        to_review_count += missing_attribution

    for inv in in_period:
        lines = inv.vat_lines
        if inv.direction == "produit" and not franchise_base:
            for line in lines:
                bucket = collected_by_rate.setdefault(
                    line.rate_bp, {"base_ht_cents": 0, "vat_cents": 0}
                )
                bucket["base_ht_cents"] += line.base_ht_cents
                bucket["vat_cents"] += line.vat_cents
                collected_contrib.setdefault(line.rate_bp, []).append((inv, line))
        elif inv.direction == "charge":
            total_vat = sum(l.vat_cents for l in lines)
            deductible = apply_deduction(total_vat, inv.deduction_coef_milli)
            if inv.autoliquidation and not franchise_base:
                # Autoliquidation : collectée ET déductible
                for line in lines:
                    bucket = collected_by_rate.setdefault(
                        line.rate_bp, {"base_ht_cents": 0, "vat_cents": 0}
                    )
                    bucket["base_ht_cents"] += line.base_ht_cents
                    bucket["vat_cents"] += line.vat_cents
                    collected_contrib.setdefault(line.rate_bp, []).append((inv, line))
            if inv.is_immobilisation:
                deductible_assets += deductible
                if deductible:
                    asset_contrib.append(
                        LineContribution(
                            invoice_id=inv.id,
                            amount_cents=deductible,
                            third_party_name=inv.third_party_name,
                            invoice_number=inv.invoice_number,
                            document_id=str(inv.document_id) if inv.document_id else None,
                        )
                    )
            else:
                deductible_other += deductible
                if deductible:
                    other_contrib.append(
                        LineContribution(
                            invoice_id=inv.id,
                            amount_cents=deductible,
                            third_party_name=inv.third_party_name,
                            invoice_number=inv.invoice_number,
                            document_id=str(inv.document_id) if inv.document_id else None,
                        )
                    )

    collected_total = sum(b["vat_cents"] for b in collected_by_rate.values())
    net = net_vat_due(
        collected_total,
        deductible_assets,
        deductible_other,
        carried_credit_cents,
    )

    lines_out: list[Ca3LineResult] = []
    for spec in config["lines"]:
        kind = spec["kind"]
        rate = spec.get("rate_bp")
        amount = 0
        contribs: list[LineContribution] = []
        if kind == "collected_base" and rate is not None:
            amount = collected_by_rate.get(rate, {}).get("base_ht_cents", 0)
            for inv, line in collected_contrib.get(rate, []):
                contribs.append(
                    LineContribution(
                        invoice_id=inv.id,
                        amount_cents=line.base_ht_cents,
                        third_party_name=inv.third_party_name,
                        invoice_number=inv.invoice_number,
                        document_id=str(inv.document_id) if inv.document_id else None,
                    )
                )
        elif kind == "collected_tax" and rate is not None:
            amount = collected_by_rate.get(rate, {}).get("vat_cents", 0)
            for inv, line in collected_contrib.get(rate, []):
                contribs.append(
                    LineContribution(
                        invoice_id=inv.id,
                        amount_cents=line.vat_cents,
                        third_party_name=inv.third_party_name,
                        invoice_number=inv.invoice_number,
                        document_id=str(inv.document_id) if inv.document_id else None,
                    )
                )
        elif kind == "deductible_assets":
            amount = deductible_assets
            contribs = asset_contrib
        elif kind == "deductible_other":
            amount = deductible_other
            contribs = other_contrib
        elif kind == "carried_credit":
            amount = carried_credit_cents
        elif kind == "net_due":
            amount = max(net, 0)
        elif kind == "net_credit":
            amount = max(-net, 0)
        elif kind == "net":
            amount = net
        lines_out.append(
            Ca3LineResult(
                code=spec["code"],
                form_line=spec["form_line"],
                label=spec["label"],
                kind=kind,
                rate_bp=rate,
                amount_cents=amount,
                invoice_ids=list({str(c.invoice_id) for c in contribs}),
                contributions=contribs,
            )
        )

    mapped_rates = {
        int(spec["rate_bp"])
        for spec in config["lines"]
        if spec.get("rate_bp") is not None
    }
    for rate_bp, bucket in sorted(collected_by_rate.items()):
        if rate_bp in mapped_rates:
            continue
        if bucket.get("vat_cents", 0) == 0 and bucket.get("base_ht_cents", 0) == 0:
            continue
        rate_label = f"{rate_bp / 100:.2f}".rstrip("0").rstrip(".")
        alerts.append(
            f"Taux {rate_label} % présent dans les factures mais absent du "
            f"mapping CA3 {config.get('year', year)} — inclus dans le net, "
            "hors lignes de formulaire. Vérifier la notice / config."
        )
        for kind_suffix, amount_key, code_prefix in (
            ("base", "base_ht_cents", "XBASE"),
            ("tax", "vat_cents", "XTAX"),
        ):
            contribs = []
            for inv, line in collected_contrib.get(rate_bp, []):
                cents = line.base_ht_cents if amount_key == "base_ht_cents" else line.vat_cents
                contribs.append(
                    LineContribution(
                        invoice_id=inv.id,
                        amount_cents=cents,
                        third_party_name=inv.third_party_name,
                        invoice_number=inv.invoice_number,
                        document_id=str(inv.document_id) if inv.document_id else None,
                    )
                )
            lines_out.append(
                Ca3LineResult(
                    code=f"{code_prefix}_{rate_bp}",
                    form_line="—",
                    label=f"Hors mapping — taux {rate_label} % ({kind_suffix})",
                    kind="collected_base" if kind_suffix == "base" else "collected_tax",
                    rate_bp=rate_bp,
                    amount_cents=bucket.get(amount_key, 0),
                    invoice_ids=list({str(c.invoice_id) for c in contribs}),
                    contributions=contribs,
                )
            )

    return VatReturnResult(
        organization_id=organization_id,
        period_label=period.label,
        period_start=period.start,
        period_end=period.end,
        regime=regime,
        form_year=config.get("year", year),
        franchise_base=franchise_base,
        carried_credit_cents=carried_credit_cents,
        collected_by_rate={int(k): v for k, v in collected_by_rate.items()},
        deductible_assets_cents=deductible_assets,
        deductible_other_cents=deductible_other,
        collected_total_cents=collected_total,
        net_cents=net,
        lines=lines_out,
        invoice_ids=[str(i.id) for i in in_period],
        to_review_count=to_review_count,
        line_numbers_warning=config.get(
            "line_numbers_warning",
            "Numéros de ligne à vérifier avec la notice officielle 3310-CA3.",
        ),
        disclaimer=config.get(
            "disclaimer",
            "Outil d'aide à la préparation. Vérifier avec la notice officielle.",
        ),
        alerts=alerts,
    )
