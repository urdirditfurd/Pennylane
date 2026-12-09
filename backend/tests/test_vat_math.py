"""Tests unitaires — calculs TVA (multi-taux, arrondis, déductibilité, autoliquidation)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.vat_math import (
    VatLineCents,
    aggregate_collected_by_rate,
    apply_deduction,
    check_invoice_consistency,
    deductible_vat,
    ht_from_ttc,
    net_vat_due,
    vat_from_ht,
)


def test_vat_from_ht_standard_rates():
    assert vat_from_ht(10_000, 2000) == 2_000
    assert vat_from_ht(10_000, 1000) == 1_000
    assert vat_from_ht(10_000, 550) == 550
    assert vat_from_ht(10_000, 210) == 210
    assert vat_from_ht(10_000, 0) == 0


def test_vat_rounding_half_up():
    # 1,00 € HT à 20 % = 0,20 €
    assert vat_from_ht(100, 2000) == 20
    # 33,33 € HT à 20 % = 6,666 → 6,67
    assert vat_from_ht(3333, 2000) == 667


def test_ht_from_ttc():
    assert ht_from_ttc(12_000, 2000) == 10_000
    assert ht_from_ttc(1000, 0) == 1000


def test_restaurant_multi_rate_ticket():
    """Ticket restaurant 10 % + 20 % (seed)."""
    lines = [
        VatLineCents(1000, 2800, 280),
        VatLineCents(2000, 1200, 240),
    ]
    check = check_invoice_consistency(lines, 4000, 520, 4520)
    assert check.ok
    assert check.expected_ttc_cents == 4520


def test_consistency_detects_mismatch():
    lines = [VatLineCents(2000, 10000, 2000)]
    check = check_invoice_consistency(lines, 10000, 2000, 11900)
    assert not check.ok
    assert check.delta_cents == 100


def test_unknown_rate():
    lines = [VatLineCents(750, 10000, 750)]
    check = check_invoice_consistency(lines, 10000, 750, 10750)
    assert not check.ok
    assert 750 in check.unknown_rates


def test_tolerance_one_cent():
    lines = [VatLineCents(2000, 10000, 2001)]  # +1¢ vs 2000 attendu
    check = check_invoice_consistency(lines, 10000, 2001, 12001, tolerance_cents=1)
    assert check.ok


def test_partial_deduction_carburant_80():
    assert apply_deduction(1100, 800) == 880
    assets, other = deductible_vat(
        [VatLineCents(2000, 5500, 1100)],
        coef_milli=800,
        is_immobilisation=False,
    )
    assert assets == 0
    assert other == 880


def test_immobilisation_full_deduction():
    assets, other = deductible_vat(
        [VatLineCents(2000, 120000, 24000)],
        coef_milli=1000,
        is_immobilisation=True,
    )
    assert assets == 24000
    assert other == 0


def test_zero_deduction_gifts():
    assert apply_deduction(5000, 0) == 0


def test_autoliquidation_collected_and_deductible():
    lines = [VatLineCents(2000, 10000, 2000)]
    collected = aggregate_collected_by_rate([(lines, True)])
    assert collected[2000]["vat_cents"] == 2000
    assets, other = deductible_vat(lines, coef_milli=1000, is_immobilisation=False)
    assert other == 2000
    # Nette = collectée - déductible = 0 (hors crédit reporté)
    assert net_vat_due(2000, 0, 2000, 0) == 0


def test_carried_credit():
    # Collecté 500, déductible 800, crédit reporté 200 → crédit 500
    assert net_vat_due(500, 0, 800, 200) == -500


def test_net_to_pay():
    assert net_vat_due(40_000, 24_000, 5_000, 0) == 11_000


def test_supermarket_mixed_rates():
    lines = [
        VatLineCents(550, 1800, 99),
        VatLineCents(2000, 420, 84),
    ]
    check = check_invoice_consistency(lines, 2220, 183, 2403)
    assert check.ok
