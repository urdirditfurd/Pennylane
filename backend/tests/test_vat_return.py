"""Tests obligatoires — moteur CA3."""

from __future__ import annotations

import sys
import uuid
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.period_rules import Period, attribution_field, parse_period_label
from app.services.vat_math import VatLineCents, apply_deduction, vat_from_ht
from app.services.vat_return import InvoiceInput, compute_vat_return, load_ca3_config

ORG = uuid.uuid4()
PERIOD = Period(date(2026, 1, 1), date(2026, 1, 31), "2026-01")
CA3 = load_ca3_config(2026)


def _inv(**kwargs) -> InvoiceInput:
    defaults = dict(
        id=uuid.uuid4(),
        direction="charge",
        goods_or_services="goods",
        invoice_date=date(2026, 1, 15),
        payment_date=None,
        vat_lines=[VatLineCents(2000, 10000, 2000)],
        status="validated",
    )
    defaults.update(kwargs)
    return InvoiceInput(**defaults)


def test_ca3_config_has_line_warning():
    assert "3310-CA3" in CA3["line_numbers_warning"]


def test_restaurant_multi_rate_collected_and_deductible():
    """Ticket restaurant 10 % + 20 % en charge → déductible autres."""
    inv = _inv(
        direction="charge",
        goods_or_services="services",
        payment_date=date(2026, 1, 15),
        vat_lines=[
            VatLineCents(1000, 2800, 280),
            VatLineCents(2000, 1200, 240),
        ],
    )
    result = compute_vat_return(
        ORG, PERIOD, [inv], ca3_config=CA3, carried_credit_cents=0
    )
    assert result.deductible_other_cents == 520
    assert result.deductible_assets_cents == 0
    assert result.collected_total_cents == 0


def test_carburant_80_percent_deduction():
    inv = _inv(
        vat_lines=[VatLineCents(2000, 5500, 1100)],
        deduction_coef_milli=800,
    )
    result = compute_vat_return(ORG, PERIOD, [inv], ca3_config=CA3)
    assert apply_deduction(1100, 800) == 880
    assert result.deductible_other_cents == 880


def test_immobilisation_deductible():
    inv = _inv(
        vat_lines=[VatLineCents(2000, 120000, 24000)],
        is_immobilisation=True,
    )
    result = compute_vat_return(ORG, PERIOD, [inv], ca3_config=CA3)
    assert result.deductible_assets_cents == 24000
    assert result.deductible_other_cents == 0
    immo_line = next(l for l in result.lines if l.code == "IMMO")
    assert immo_line.amount_cents == 24000
    assert str(inv.id) in immo_line.invoice_ids


def test_autoliquidation_intracommunautaire():
    inv = _inv(
        direction="charge",
        vat_lines=[VatLineCents(2000, 10000, 2000)],
        autoliquidation=True,
    )
    result = compute_vat_return(ORG, PERIOD, [inv], ca3_config=CA3)
    assert result.collected_total_cents == 2000
    assert result.deductible_other_cents == 2000
    assert result.net_cents == 0
    tax_20 = next(l for l in result.lines if l.code == "A2")
    assert tax_20.amount_cents == 2000


def test_carried_credit_two_periods():
    # Période 1 : crédit 500 €
    sale = _inv(
        direction="produit",
        goods_or_services="goods",
        vat_lines=[VatLineCents(2000, 1000, 200)],
    )
    purchase = _inv(
        direction="charge",
        vat_lines=[VatLineCents(2000, 5000, 1000)],
    )
    p1 = compute_vat_return(
        ORG, PERIOD, [sale, purchase], ca3_config=CA3, carried_credit_cents=0
    )
    assert p1.net_cents == 200 - 1000  # -800
    credit = -p1.net_cents
    # Période 2 : report du crédit
    p2_period = Period(date(2026, 2, 1), date(2026, 2, 28), "2026-02")
    sale2 = _inv(
        direction="produit",
        invoice_date=date(2026, 2, 10),
        vat_lines=[VatLineCents(2000, 10000, 2000)],
    )
    p2 = compute_vat_return(
        ORG,
        p2_period,
        [sale2],
        ca3_config=CA3,
        carried_credit_cents=credit,
    )
    assert p2.carried_credit_cents == 800
    assert p2.net_cents == 2000 - 800  # 1200


def test_service_sale_collected_on_payment_month():
    """Facturée en janvier, encaissée en février → période février."""
    inv = _inv(
        direction="produit",
        goods_or_services="services",
        invoice_date=date(2026, 1, 20),
        payment_date=date(2026, 2, 5),
        vat_lines=[VatLineCents(2000, 200000, 40000)],
    )
    jan = compute_vat_return(ORG, PERIOD, [inv], ca3_config=CA3)
    assert jan.collected_total_cents == 0
    feb = Period(date(2026, 2, 1), date(2026, 2, 28), "2026-02")
    feb_res = compute_vat_return(ORG, feb, [inv], ca3_config=CA3)
    assert feb_res.collected_total_cents == 40000


def test_rounding_centime():
    assert vat_from_ht(3333, 2000) == 667
    inv = _inv(vat_lines=[VatLineCents(2000, 3333, 667)])
    result = compute_vat_return(ORG, PERIOD, [inv], ca3_config=CA3)
    assert result.deductible_other_cents == 667


def test_only_validated_invoices_counted():
    ok = _inv(status="validated")
    pending = _inv(status="to_review", vat_lines=[VatLineCents(2000, 99900, 19980)])
    result = compute_vat_return(
        ORG, PERIOD, [ok, pending], ca3_config=CA3, to_review_count=1
    )
    assert result.deductible_other_cents == 2000
    assert any("À vérifier" in a or "verifier" in a.lower() or "vérifier" in a for a in result.alerts)


def test_period_attribution_rules_parametrizable():
    assert attribution_field("produit", "services", debit_option=False) == "payment_date"
    assert attribution_field("produit", "services", debit_option=True) == "invoice_date"
    assert attribution_field("charge", "goods", debit_option=False) == "invoice_date"
    assert attribution_field("charge", "services", debit_option=False) == "payment_date"


def test_parse_period_monthly():
    p = parse_period_label("2026-03", "reel_normal_mensuel")
    assert p.start == date(2026, 3, 1)
    assert p.end == date(2026, 3, 31)


def test_traceability_click_through():
    inv = _inv(
        direction="produit",
        third_party_name="Client X",
        invoice_number="F-1",
        vat_lines=[VatLineCents(2000, 10000, 2000)],
    )
    result = compute_vat_return(ORG, PERIOD, [inv], ca3_config=CA3)
    line = next(l for l in result.lines if l.code == "A2")
    assert len(line.contributions) == 1
    assert line.contributions[0].third_party_name == "Client X"


def test_locked_invoice_cannot_be_modified_validation():
    """validation_errors refuse une pièce locked."""
    from app.models.entities import (
        Direction,
        GoodsOrServices,
        Invoice,
        InvoiceStatus,
    )
    from app.services.invoice_service import validation_errors

    inv = Invoice(
        organization_id=ORG,
        direction=Direction.charge,
        goods_or_services=GoodsOrServices.goods,
        invoice_date=date(2026, 1, 1),
        total_ht_cents=100,
        total_tva_cents=20,
        total_ttc_cents=120,
        status=InvoiceStatus.declared,
        locked=True,
    )
    errors = validation_errors(inv)
    assert any("verrouill" in e.lower() for e in errors)


def test_franchise_base_skips_collected():
    inv = _inv(
        direction="produit",
        vat_lines=[VatLineCents(2000, 10000, 2000)],
    )
    result = compute_vat_return(
        ORG, PERIOD, [inv], ca3_config=CA3, franchise_base=True
    )
    assert result.collected_total_cents == 0


def test_service_charge_without_payment_date_is_flagged():
    inv = _inv(
        direction="charge",
        goods_or_services="services",
        invoice_date=date(2026, 1, 10),
        payment_date=None,
        vat_lines=[VatLineCents(2000, 10000, 2000)],
    )
    result = compute_vat_return(ORG, PERIOD, [inv], ca3_config=CA3)
    assert result.deductible_other_cents == 0
    assert result.to_review_count >= 1
    assert any("rattachement" in a for a in result.alerts)


def test_unmapped_dom_rate_emits_alert_and_extra_lines():
    inv = _inv(
        direction="produit",
        vat_lines=[VatLineCents(850, 10000, 850)],
    )
    result = compute_vat_return(ORG, PERIOD, [inv], ca3_config=CA3)
    assert result.collected_total_cents == 850
    assert any("8.5" in a or "hors" in a.lower() or "absent" in a for a in result.alerts)
    assert any(l.code.startswith("XTAX_") for l in result.lines)


def test_service_purchase_requires_payment_date_to_validate():
    from app.models.entities import Direction, GoodsOrServices, Invoice, InvoiceStatus
    from app.services.invoice_service import validation_errors

    inv = Invoice(
        organization_id=ORG,
        direction=Direction.charge,
        goods_or_services=GoodsOrServices.services,
        invoice_date=date(2026, 1, 1),
        payment_date=None,
        total_ht_cents=100,
        total_tva_cents=20,
        total_ttc_cents=120,
        status=InvoiceStatus.to_review,
        locked=False,
    )
    errors = validation_errors(inv)
    assert any("paiement" in e.lower() or "encaissement" in e.lower() for e in errors)


def test_immediate_previous_period_monthly():
    from app.services.period_rules import immediate_previous_period

    feb = Period(date(2026, 2, 1), date(2026, 2, 28), "2026-02")
    prev = immediate_previous_period(feb, "reel_normal_mensuel")
    assert prev is not None
    assert prev.label == "2026-01"
