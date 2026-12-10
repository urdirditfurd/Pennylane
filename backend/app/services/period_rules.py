"""Règles paramétrables de rattachement facture → période."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Literal, Protocol


DateField = Literal["invoice_date", "payment_date"]


class InvoiceLike(Protocol):
    direction: Any
    goods_or_services: Any
    invoice_date: date | None
    payment_date: date | None


@dataclass(frozen=True)
class Period:
    start: date
    end: date
    label: str

    def contains(self, d: date) -> bool:
        return self.start <= d <= self.end


def load_period_rules(config_path: Path | None = None) -> dict[str, Any]:
    candidates = []
    if config_path:
        candidates.append(config_path / "period_rules.json")
    candidates.extend(
        [
            Path("/app/config/period_rules.json"),
            Path(__file__).resolve().parents[3] / "config" / "period_rules.json",
        ]
    )
    for path in candidates:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    raise FileNotFoundError("period_rules.json introuvable")


def attribution_field(
    direction: str,
    goods_or_services: str,
    *,
    debit_option: bool,
    rules: dict[str, Any] | None = None,
) -> DateField:
    rules = rules or load_period_rules()
    field = rules["attribution"][direction][goods_or_services]
    if debit_option:
        override = (
            rules.get("debit_option", {})
            .get("override", {})
            .get(direction, {})
            .get(goods_or_services)
        )
        if override:
            field = override
    if field not in ("invoice_date", "payment_date"):
        raise ValueError(f"Champ d'attribution invalide : {field}")
    return field  # type: ignore[return-value]


def invoice_attribution_date(
    invoice: InvoiceLike,
    *,
    debit_option: bool = False,
    rules: dict[str, Any] | None = None,
) -> date | None:
    direction = (
        invoice.direction.value
        if hasattr(invoice.direction, "value")
        else str(invoice.direction)
    )
    gos = (
        invoice.goods_or_services.value
        if hasattr(invoice.goods_or_services, "value")
        else str(invoice.goods_or_services)
    )
    field = attribution_field(
        direction, gos, debit_option=debit_option, rules=rules
    )
    return getattr(invoice, field)


def periods_for_regime(year: int, month: int | None, regime: str) -> list[Period]:
    """Génère les périodes sélectionnables pour un régime donné."""
    if regime == "reel_normal_mensuel":
        if month is None:
            return [
                Period(
                    date(year, m, 1),
                    _month_end(year, m),
                    f"{year}-{m:02d}",
                )
                for m in range(1, 13)
            ]
        return [
            Period(date(year, month, 1), _month_end(year, month), f"{year}-{month:02d}")
        ]
    if regime == "reel_normal_trimestriel":
        quarters = [(1, 3), (4, 6), (7, 9), (10, 12)]
        out: list[Period] = []
        for i, (a, b) in enumerate(quarters, start=1):
            out.append(
                Period(
                    date(year, a, 1),
                    _month_end(year, b),
                    f"{year}-T{i}",
                )
            )
        return out
    # réel simplifié : année civile (CA12) — acomptes gérés plus tard
    return [Period(date(year, 1, 1), date(year, 12, 31), f"{year}")]


def immediate_previous_period(period: Period, regime: str) -> Period | None:
    """Période chronologiquement précédente pour le même régime."""
    year = period.start.year
    candidates = periods_for_regime(year - 1, None, regime) + periods_for_regime(
        year, None, regime
    )
    earlier = [p for p in candidates if p.end < period.start]
    if not earlier:
        return None
    return max(earlier, key=lambda p: p.end)


def parse_period_label(label: str, regime: str) -> Period:
    if regime == "reel_normal_mensuel" or (
        len(label) == 7 and label[4] == "-" and label[5:].isdigit()
    ):
        y, m = label.split("-")
        year, month = int(y), int(m)
        return Period(date(year, month, 1), _month_end(year, month), label)
    if "-T" in label:
        y, t = label.split("-T")
        year, q = int(y), int(t)
        starts = {1: 1, 2: 4, 3: 7, 4: 10}
        ends = {1: 3, 2: 6, 3: 9, 4: 12}
        return Period(
            date(year, starts[q], 1),
            _month_end(year, ends[q]),
            label,
        )
    year = int(label)
    return Period(date(year, 1, 1), date(year, 12, 31), label)


def _month_end(year: int, month: int) -> date:
    if month == 12:
        return date(year, 12, 31)
    return date(year, month + 1, 1).fromordinal(
        date(year, month + 1, 1).toordinal() - 1
    )
