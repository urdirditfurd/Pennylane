"""Exports PDF / CSV / XLSX / ZIP pour une déclaration CA3."""

from __future__ import annotations

import csv
import io
import re
import zipfile
from pathlib import Path

from openpyxl import Workbook
from fpdf import FPDF

from app.services.vat_return import VatReturnResult

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
_UNSAFE_ZIP_CHARS = re.compile(r"[^\w.\- ()\[\]]+", re.UNICODE)


def euros(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    cents = abs(cents)
    return f"{sign}{cents // 100},{cents % 100:02d} EUR"


def pdf_latin1(text: str) -> str:
    """Helvetica = Latin-1 : remplace les glyphes hors encodage."""
    return (
        text.replace("—", "-")
        .replace("–", "-")
        .replace("→", "->")
        .replace("€", "EUR")
        .replace("«", '"')
        .replace("»", '"')
        .encode("latin-1", "replace")
        .decode("latin-1")
    )


def excel_safe_text(value: str | None) -> str:
    """Neutralise les préfixes de formule Excel/LibreOffice (CSV/XLSX)."""
    text = value or ""
    if text and text[0] in _FORMULA_PREFIXES:
        return f"'{text}"
    return text


def safe_zip_entry_name(filename: str, *, fallback: str = "document") -> str:
    """Nom d'entrée ZIP sans traversal (`../`) ni caractères de contrôle."""
    base = Path(str(filename).replace("\\", "/")).name.strip()
    base = base.replace("\x00", "")
    if not base or base in {".", ".."}:
        base = fallback
    cleaned = _UNSAFE_ZIP_CHARS.sub("_", base).strip("._")
    return cleaned or fallback


def export_csv(result: VatReturnResult) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";")
    writer.writerow(
        ["code", "ligne_formulaire", "libelle", "taux_bp", "montant_centimes", "montant_eur"]
    )
    for line in result.lines:
        writer.writerow(
            [
                line.code,
                line.form_line,
                line.label,
                line.rate_bp if line.rate_bp is not None else "",
                line.amount_cents,
                euros(line.amount_cents),
            ]
        )
    return buf.getvalue().encode("utf-8-sig")


def export_xlsx(result: VatReturnResult) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "CA3"
    ws.append(
        ["code", "ligne_formulaire", "libelle", "taux_bp", "montant_centimes", "montant_eur"]
    )
    for line in result.lines:
        ws.append(
            [
                line.code,
                line.form_line,
                line.label,
                line.rate_bp if line.rate_bp is not None else "",
                line.amount_cents,
                euros(line.amount_cents),
            ]
        )
    detail = wb.create_sheet("Detail")
    detail.append(
        ["code_ligne", "facture_id", "tiers", "numero", "montant_centimes"]
    )
    for line in result.lines:
        for c in line.contributions:
            detail.append(
                [
                    line.code,
                    str(c.invoice_id),
                    excel_safe_text(c.third_party_name),
                    excel_safe_text(c.invoice_number),
                    c.amount_cents,
                ]
            )
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def export_pdf(result: VatReturnResult) -> bytes:
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, pdf_latin1("TVA Facile - Recapitulatif CA3"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", size=10)
    pdf.multi_cell(0, 6, pdf_latin1(result.disclaimer))
    pdf.ln(2)
    pdf.multi_cell(0, 6, pdf_latin1(result.line_numbers_warning))
    pdf.ln(4)
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(0, 8, pdf_latin1(f"Periode : {result.period_label}"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", size=10)
    pdf.cell(
        0,
        6,
        pdf_latin1(
            f"{result.period_start.isoformat()} -> {result.period_end.isoformat()}"
            f"  |  Regime : {result.regime}"
        ),
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.ln(4)

    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(22, 7, "Ligne", border=1)
    pdf.cell(100, 7, "Libelle", border=1)
    pdf.cell(40, 7, "Montant", border=1, new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", size=9)
    for line in result.lines:
        pdf.cell(22, 7, pdf_latin1(line.form_line), border=1)
        pdf.cell(100, 7, pdf_latin1(line.label[:55]), border=1)
        pdf.cell(40, 7, euros(line.amount_cents), border=1, new_x="LMARGIN", new_y="NEXT")

    pdf.ln(6)
    if result.net_cents >= 0:
        pdf.set_font("Helvetica", "B", 12)
        pdf.cell(
            0,
            8,
            pdf_latin1(f"TVA nette a payer : {euros(result.net_cents)}"),
            new_x="LMARGIN",
            new_y="NEXT",
        )
    else:
        pdf.set_font("Helvetica", "B", 12)
        pdf.cell(
            0,
            8,
            pdf_latin1(f"Credit de TVA : {euros(-result.net_cents)}"),
            new_x="LMARGIN",
            new_y="NEXT",
        )

    for alert in result.alerts:
        pdf.set_font("Helvetica", size=9)
        pdf.multi_cell(0, 5, pdf_latin1(f"! {alert}"))

    out = pdf.output()
    if isinstance(out, (bytes, bytearray)):
        return bytes(out)
    return str(out).encode("latin-1")


def export_zip_justificatifs(
    result: VatReturnResult,
    document_paths: list[tuple[str, Path]],
) -> bytes:
    """document_paths: (archive_name, absolute_path)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            f"ca3_{result.period_label}_recap.csv",
            export_csv(result),
        )
        used_names: set[str] = set()
        for index, (name, path) in enumerate(document_paths):
            if path.exists() and path.is_file() and path.stat().st_size > 0:
                safe_name = safe_zip_entry_name(name, fallback=f"document_{index + 1}")
                if safe_name in used_names:
                    stem = Path(safe_name).stem
                    suffix = Path(safe_name).suffix
                    safe_name = f"{stem}_{index + 1}{suffix}"
                used_names.add(safe_name)
                zf.write(path, arcname=f"justificatifs/{safe_name}")
    return buf.getvalue()
