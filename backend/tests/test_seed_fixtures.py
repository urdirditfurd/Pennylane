"""Cohérence des 10 factures seed (centimes, multi-taux)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from app.services.vat_math import VatLineCents, check_invoice_consistency, vat_from_ht


# Miroir compact du seed (évite d'importer asyncio/SQLAlchemy)
SEED_LINES = [
    ("restaurant", [(1000, 2800, 280), (2000, 1200, 240)]),
    ("saas", [(2000, 4900, 980)]),
    ("telecom", [(2000, 3333, 667)]),
    ("carburant", [(2000, 5500, 1100)]),
    ("fournitures", [(2000, 2500, 500)]),
    ("immo", [(2000, 120000, 24000)]),
    ("honoraires", [(2000, 150000, 30000)]),
    ("alimentation", [(550, 1800, 99), (2000, 420, 84)]),
    ("vente_service", [(2000, 200000, 40000)]),
    ("vente_biens", [(2000, 80000, 16000), (1000, 5000, 500)]),
]


def test_ten_seed_invoices():
    assert len(SEED_LINES) == 10


def test_each_seed_invoice_consistent():
    for name, raw in SEED_LINES:
        lines = [VatLineCents(r, b, v) for r, b, v in raw]
        ht = sum(l.base_ht_cents for l in lines)
        tva = sum(l.vat_cents for l in lines)
        ttc = ht + tva
        check = check_invoice_consistency(lines, ht, tva, ttc)
        assert check.ok, f"{name}: {check.line_errors} unknown={check.unknown_rates}"


def test_restaurant_has_two_rates():
    rates = {r for r, _, _ in dict(SEED_LINES)["restaurant"]}
    assert rates == {1000, 2000}


def test_telecom_rounding_matches_helper():
    assert vat_from_ht(3333, 2000) == 667
