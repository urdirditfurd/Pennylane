import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, euros, type Invoice } from "../api/client";
import { t } from "../i18n/fr";

export default function ReviewPage() {
  const m = t();
  const [items, setItems] = useState<Invoice[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .listInvoices({ status: "to_review" })
      .then((r) => setItems(r.items))
      .catch((e) => setError(String(e)));
  }, []);

  return (
    <section>
      <h2>{m.nav.review}</h2>
      <p className="muted">{items.length} pièce(s) en attente de validation</p>
      {error && <p className="error">{error}</p>}
      <div className="card-list" style={{ marginTop: 16 }}>
        {items.map((inv) => (
          <Link key={inv.id} to={`/factures/${inv.id}`} className="invoice-card">
            <div className="row" style={{ justifyContent: "space-between" }}>
              <strong>{inv.third_party_name || "Tiers inconnu"}</strong>
              <span className="pill warn">{m.status.to_review}</span>
            </div>
            <div className="muted">
              {inv.invoice_date || "—"} · {inv.nature_label || "Sans nature"}
            </div>
            <div className="row" style={{ justifyContent: "space-between" }}>
              <span>{euros(inv.total_ttc_cents)}</span>
              {inv.duplicate_suspect && <span className="pill danger">Doublon ?</span>}
              {inv.immobilisation_suggested && (
                <span className="pill">Immobilisation ?</span>
              )}
            </div>
          </Link>
        ))}
        {items.length === 0 && !error && (
          <p className="muted">Rien à vérifier pour le moment.</p>
        )}
      </div>
    </section>
  );
}
