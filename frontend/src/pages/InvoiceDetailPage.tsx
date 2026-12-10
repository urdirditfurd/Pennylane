import { FormEvent, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, euros, rateLabel, type Invoice, type Nature } from "../api/client";
import { t } from "../i18n/fr";

function isPdf(inv: Invoice): boolean {
  const name = (inv.document_filename || "").toLowerCase();
  return name.endsWith(".pdf");
}

export default function InvoiceDetailPage() {
  const { id } = useParams();
  const m = t();
  const [inv, setInv] = useState<Invoice | null>(null);
  const [natures, setNatures] = useState<Nature[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!id) return;
    Promise.all([api.getInvoice(id), api.natures()])
      .then(([invoice, n]) => {
        setInv(invoice);
        setNatures(n);
      })
      .catch((e) => setError(String(e)));
  }, [id]);

  if (!inv) {
    return <p className="muted">{error || "Chargement…"}</p>;
  }

  async function persistEdits(): Promise<Invoice> {
    if (!inv) throw new Error("Facture absente");
    return api.updateInvoice(inv.id, {
      direction: inv.direction,
      goods_or_services: inv.goods_or_services,
      third_party_name: inv.third_party_name,
      nature_id: inv.nature_id,
      invoice_number: inv.invoice_number,
      invoice_date: inv.invoice_date,
      payment_date: inv.payment_date,
      payment_method: inv.payment_method,
      deduction_coef_milli: inv.deduction_coef_milli,
      autoliquidation: inv.autoliquidation,
      is_immobilisation: inv.is_immobilisation,
      vat_lines: inv.vat_lines.map((l) => ({
        rate_bp: l.rate_bp,
        base_ht_cents: l.base_ht_cents,
        vat_cents: l.vat_cents,
      })),
      notes: inv.notes,
    });
  }

  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      setInv(await persistEdits());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erreur");
    } finally {
      setBusy(false);
    }
  }

  async function validate() {
    setBusy(true);
    setError(null);
    try {
      // Toujours enregistrer le formulaire avant de valider
      const saved = await persistEdits();
      setInv(saved);
      const updated = await api.validateInvoice(saved.id);
      setInv(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erreur");
    } finally {
      setBusy(false);
    }
  }

  const fileUrl = inv.document_id
    ? `/api/documents/${inv.document_id}/file`
    : null;

  return (
    <section>
      <p className="muted">
        <Link to="/review">← Retour</Link>
      </p>
      <h2>{inv.third_party_name || "Facture"}</h2>
      {inv.immobilisation_suggested && (
        <p className="pill warn" style={{ marginTop: 8 }}>
          {m.invoice.suggestedAsset}
        </p>
      )}
      {inv.regularization_needed && (
        <p className="error" style={{ marginTop: 8 }}>
          Régularisation nécessaire : cette facture tombe sur une période déjà
          déclarée.
        </p>
      )}
      {inv.locked && (
        <p className="pill" style={{ marginTop: 8 }}>
          Pièce verrouillée (période déclarée)
        </p>
      )}

      <div className="split" style={{ marginTop: 16 }}>
        <div className="preview-pane">
          {fileUrl ? (
            isPdf(inv) ? (
              <embed
                src={fileUrl}
                type="application/pdf"
                width="100%"
                height="100%"
                style={{ minHeight: "70vh", border: 0 }}
              />
            ) : (
              <img src={fileUrl} alt="Pièce" />
            )
          ) : (
            <span>Pas de fichier (saisie manuelle / seed)</span>
          )}
        </div>

        <form className="form-grid" onSubmit={save}>
          <label>
            Tiers
            <input
              value={inv.third_party_name || ""}
              onChange={(e) => setInv({ ...inv, third_party_name: e.target.value })}
            />
          </label>
          <label>
            N° facture
            <input
              value={inv.invoice_number || ""}
              onChange={(e) => setInv({ ...inv, invoice_number: e.target.value })}
            />
          </label>
          <label>
            {m.invoice.date}
            <input
              type="date"
              value={inv.invoice_date || ""}
              onChange={(e) => setInv({ ...inv, invoice_date: e.target.value })}
            />
          </label>
          <label>
            {m.invoice.paymentDate}
            <input
              type="date"
              value={inv.payment_date || ""}
              onChange={(e) => setInv({ ...inv, payment_date: e.target.value || null })}
            />
          </label>
          <label>
            Sens
            <select
              value={inv.direction}
              onChange={(e) =>
                setInv({
                  ...inv,
                  direction: e.target.value as Invoice["direction"],
                })
              }
            >
              <option value="charge">Charge</option>
              <option value="produit">Produit</option>
            </select>
          </label>
          <label>
            Biens / services
            <select
              value={inv.goods_or_services}
              onChange={(e) =>
                setInv({
                  ...inv,
                  goods_or_services: e.target.value as Invoice["goods_or_services"],
                })
              }
            >
              <option value="goods">Biens</option>
              <option value="services">Services</option>
            </select>
          </label>
          <label>
            {m.invoice.nature}
            <select
              value={inv.nature_id || ""}
              onChange={(e) => {
                const natureId = e.target.value || null;
                const nature = natures.find((n) => n.id === natureId);
                setInv({
                  ...inv,
                  nature_id: natureId,
                  // Nouvelle nature → coef par défaut ; clear → conserver le coef courant
                  deduction_coef_milli: nature
                    ? nature.default_deduction_coef_milli
                    : inv.deduction_coef_milli,
                });
              }}
            >
              <option value="">—</option>
              {natures.map((n) => (
                <option key={n.id} value={n.id}>
                  {n.label}
                </option>
              ))}
            </select>
          </label>
          <label className="row">
            <input
              type="checkbox"
              checked={inv.is_immobilisation}
              onChange={(e) => setInv({ ...inv, is_immobilisation: e.target.checked })}
            />
            {m.invoice.immobilisation}
          </label>

          <div>
            <strong>Lignes TVA</strong>
            {inv.vat_lines.map((line, idx) => (
              <div key={line.id || idx} className="row" style={{ marginTop: 8 }}>
                <span className="pill">{rateLabel(line.rate_bp)}</span>
                <span>HT {euros(line.base_ht_cents)}</span>
                <span>TVA {euros(line.vat_cents)}</span>
              </div>
            ))}
            <p className="muted" style={{ marginTop: 8 }}>
              Total HT {euros(inv.total_ht_cents)} · TVA {euros(inv.total_tva_cents)} ·
              TTC {euros(inv.total_ttc_cents)}
            </p>
          </div>

          {error && <p className="error">{error}</p>}

          <div className="row">
            <button className="btn btn-secondary" type="submit" disabled={busy}>
              {m.invoice.save}
            </button>
            {inv.status !== "validated" && (
              <button
                className="btn btn-accent"
                type="button"
                disabled={busy}
                onClick={() => void validate()}
              >
                {m.invoice.validate}
              </button>
            )}
          </div>
        </form>
      </div>
    </section>
  );
}
