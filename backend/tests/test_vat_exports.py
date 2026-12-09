"""Sécurité des exports CA3 (formules Excel + noms ZIP)."""

from __future__ import annotations

import io
import zipfile
from datetime import date
from pathlib import Path
from uuid import uuid4

from app.services.exports.vat_exports import (
    excel_safe_text,
    export_xlsx,
    export_zip_justificatifs,
    safe_zip_entry_name,
)
from app.services.vat_return import (
    Ca3LineResult,
    LineContribution,
    VatReturnResult,
)


def _sample_result(*, third_party: str, invoice_number: str) -> VatReturnResult:
    inv_id = uuid4()
    return VatReturnResult(
        organization_id=uuid4(),
        period_label="2026-01",
        period_start=date(2026, 1, 1),
        period_end=date(2026, 1, 31),
        regime="reel_normal_mensuel",
        form_year=2026,
        franchise_base=False,
        carried_credit_cents=0,
        collected_by_rate={},
        deductible_assets_cents=0,
        deductible_other_cents=0,
        collected_total_cents=2000,
        net_cents=2000,
        disclaimer="test",
        line_numbers_warning="test",
        to_review_count=0,
        alerts=[],
        lines=[
            Ca3LineResult(
                code="08",
                form_line="08",
                label="TVA 20%",
                kind="collected",
                rate_bp=2000,
                amount_cents=2000,
                contributions=[
                    LineContribution(
                        invoice_id=inv_id,
                        amount_cents=2000,
                        third_party_name=third_party,
                        invoice_number=invoice_number,
                    )
                ],
            )
        ],
        invoice_ids=[str(inv_id)],
    )


def test_pdf_export_handles_unicode() -> None:
    from app.services.exports.vat_exports import export_pdf

    data = export_pdf(
        _sample_result(third_party="Café — Étoile", invoice_number="F→1")
    )
    assert data.startswith(b"%PDF")
    assert len(data) > 100


def test_excel_safe_text_prefixes() -> None:
    assert excel_safe_text("=1+1") == "'=1+1"
    assert excel_safe_text("+cmd") == "'+cmd"
    assert excel_safe_text("-2+3") == "'-2+3"
    assert excel_safe_text("@SUM(A1)") == "'@SUM(A1)"
    assert excel_safe_text("Bistrot") == "Bistrot"
    assert excel_safe_text(None) == ""


def test_xlsx_detail_escapes_formula_cells() -> None:
    from openpyxl import load_workbook

    data = export_xlsx(
        _sample_result(third_party="=HYPERLINK(\"http://evil\")", invoice_number="+1234")
    )
    wb = load_workbook(io.BytesIO(data))
    detail = wb["Detail"]
    assert detail.cell(2, 3).value == "'=HYPERLINK(\"http://evil\")"
    assert detail.cell(2, 4).value == "'+1234"


def test_safe_zip_entry_name_blocks_traversal() -> None:
    assert safe_zip_entry_name("../../outside.pdf") == "outside.pdf"
    assert safe_zip_entry_name("/etc/passwd") == "passwd"
    assert safe_zip_entry_name("..\\..\\x.pdf") == "x.pdf"
    assert safe_zip_entry_name("") == "document"
    assert safe_zip_entry_name(".") == "document"


def test_zip_arcnames_stay_under_justificatifs(tmp_path: Path) -> None:
    src = tmp_path / "real.pdf"
    src.write_bytes(b"%PDF-1.4")
    data = export_zip_justificatifs(
        _sample_result(third_party="A", invoice_number="1"),
        [("../../outside.pdf", src), ("ok.pdf", src)],
    )
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        names = zf.namelist()
    assert "justificatifs/outside.pdf" in names
    assert "justificatifs/ok.pdf" in names
    assert all(
        n == "ca3_2026-01_recap.csv" or n.startswith("justificatifs/") for n in names
    )
    assert not any(".." in n for n in names)
