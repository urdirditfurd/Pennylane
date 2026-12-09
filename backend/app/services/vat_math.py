"""Calculs TVA fiables — montants en centimes entiers, jamais en float."""

from __future__ import annotations

from dataclasses import dataclass


KNOWN_RATE_BP_DEFAULT = frozenset({0, 210, 550, 1000, 2000, 850, 125})


@dataclass(frozen=True)
class VatLineCents:
    rate_bp: int
    base_ht_cents: int
    vat_cents: int

    @property
    def ttc_cents(self) -> int:
        return self.base_ht_cents + self.vat_cents


@dataclass(frozen=True)
class ConsistencyResult:
    ok: bool
    expected_ttc_cents: int
    actual_ttc_cents: int
    delta_cents: int
    unknown_rates: list[int]
    line_errors: list[str]


def round_cents(amount: float | int) -> int:
    """Arrondi au centime le plus proche (half away from zero pour positifs)."""
    if isinstance(amount, int):
        return amount
    return int(amount + 0.5) if amount >= 0 else int(amount - 0.5)


def vat_from_ht(base_ht_cents: int, rate_bp: int) -> int:
    """TVA = HT * taux / 10000, arrondi au centime."""
    return (base_ht_cents * rate_bp + 5000) // 10_000


def ht_from_ttc(ttc_cents: int, rate_bp: int) -> int:
    """HT dérivé du TTC pour un taux unique."""
    if rate_bp == 0:
        return ttc_cents
    return (ttc_cents * 10_000) // (10_000 + rate_bp)


def apply_deduction(vat_cents: int, coef_milli: int) -> int:
    """TVA déductible = TVA * coef / 1000, arrondi au centime."""
    if coef_milli <= 0:
        return 0
    if coef_milli >= 1000:
        return vat_cents
    return (vat_cents * coef_milli + 500) // 1000


def check_line_consistency(
    line: VatLineCents, tolerance_cents: int = 1
) -> str | None:
    expected_vat = vat_from_ht(line.base_ht_cents, line.rate_bp)
    if abs(expected_vat - line.vat_cents) > tolerance_cents:
        return (
            f"taux {line.rate_bp / 100:.2f}% : TVA saisie {line.vat_cents}¢ "
            f"≠ attendue {expected_vat}¢ (±{tolerance_cents})"
        )
    return None


def check_invoice_consistency(
    lines: list[VatLineCents],
    total_ht_cents: int,
    total_tva_cents: int,
    total_ttc_cents: int,
    *,
    known_rates: frozenset[int] = KNOWN_RATE_BP_DEFAULT,
    tolerance_cents: int = 1,
) -> ConsistencyResult:
    line_errors: list[str] = []
    unknown_rates: list[int] = []
    sum_ht = 0
    sum_vat = 0

    for line in lines:
        if line.rate_bp not in known_rates:
            unknown_rates.append(line.rate_bp)
        err = check_line_consistency(line, tolerance_cents)
        if err:
            line_errors.append(err)
        sum_ht += line.base_ht_cents
        sum_vat += line.vat_cents

    expected_ttc = sum_ht + sum_vat
    delta = abs(expected_ttc - total_ttc_cents)

    if abs(sum_ht - total_ht_cents) > tolerance_cents:
        line_errors.append(
            f"somme HT lignes {sum_ht}¢ ≠ total HT {total_ht_cents}¢"
        )
    if abs(sum_vat - total_tva_cents) > tolerance_cents:
        line_errors.append(
            f"somme TVA lignes {sum_vat}¢ ≠ total TVA {total_tva_cents}¢"
        )
    if delta > tolerance_cents:
        line_errors.append(
            f"HT+TVA={expected_ttc}¢ ≠ TTC {total_ttc_cents}¢ (Δ={delta}¢)"
        )

    ok = not line_errors and not unknown_rates
    return ConsistencyResult(
        ok=ok,
        expected_ttc_cents=expected_ttc,
        actual_ttc_cents=total_ttc_cents,
        delta_cents=delta,
        unknown_rates=unknown_rates,
        line_errors=line_errors,
    )


def deductible_vat(
    lines: list[VatLineCents],
    *,
    coef_milli: int,
    is_immobilisation: bool,
    autoliquidation: bool = False,
) -> tuple[int, int]:
    """
    Retourne (tva_immo_cents, tva_autres_cents) après coefficient.
    Autoliquidation : la TVA figure aussi en collectée (géré côté agrégation).
    """
    total_vat = sum(line.vat_cents for line in lines)
    deductible = apply_deduction(total_vat, coef_milli)
    if is_immobilisation:
        return deductible, 0
    return 0, deductible


def net_vat_due(
    collected_cents: int,
    deductible_assets_cents: int,
    deductible_other_cents: int,
    carried_credit_cents: int,
) -> int:
    """
    Positif = TVA à payer ; négatif = crédit de TVA.
    """
    return (
        collected_cents
        - deductible_assets_cents
        - deductible_other_cents
        - carried_credit_cents
    )


def aggregate_collected_by_rate(
    lines_by_invoice: list[tuple[list[VatLineCents], bool]],
) -> dict[int, dict[str, int]]:
    """
    lines_by_invoice: liste de (lignes, autoliquidation).
    Pour autoliquidation, la TVA est aussi collectée.
    """
    result: dict[int, dict[str, int]] = {}
    for lines, _autoliq in lines_by_invoice:
        for line in lines:
            bucket = result.setdefault(
                line.rate_bp, {"base_ht_cents": 0, "vat_cents": 0}
            )
            bucket["base_ht_cents"] += line.base_ht_cents
            bucket["vat_cents"] += line.vat_cents
    return result
