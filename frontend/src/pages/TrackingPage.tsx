import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, euros, type Invoice } from "../api/client";
import { t } from "../i18n/fr";

export default function TrackingPage() {
  const m = t();
  const [items, setItems] = useState<Invoice[]>([]);
  const [totals, setTotals] = useState({ ht_cents: 0, tva_cents: 0, ttc_cents: 0 });
  const [status, setStatus] = useState("");
  const [direction, setDirection] = useState("");

  useEffect(() => {
    const params: Record<string, string> = {};
    if (status) params.status = status;
    if (direction) params.direction = direction;
    api.listInvoices(params).then((r) => {
      setItems(r.items);
      setTotals({
        ht_cents: r.totals.ht_cents,
        tva_cents: r.totals.tva_cents,
        ttc_cents: r.totals.ttc_cents,
      });
    });
  }, [status, direction]);

  return (
    <section>
      <h2>{m.nav.list}</h2>
      <div className="filters">
        <select value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">Tous statuts</option>
          <option value="to_review">{m.status.to_review}</option>
          <option value="validated">{m.status.validated}</option>
          <option value="processing">{m.status.processing}</option>
          <option value="declared">{m.status.declared}</option>
        </select>
        <select value={direction} onChange={(e) => setDirection(e.target.value)}>
          <option value="">Charges + Produits</option>
          <option value="charge">Charges</option>
          <option value="produit">Produits</option>
        </select>
      </div>

      <div className="card-list mobile-only">
        {items.map((inv) => (
          <Link key={inv.id} to={`/factures/${inv.id}`} className="invoice-card">
            <div className="row" style={{ justifyContent: "space-between" }}>
              <strong>{inv.third_party_name || "—"}</strong>
              <span className={`pill ${inv.status === "validated" ? "ok" : "warn"}`}>
                {m.status[inv.status as keyof typeof m.status] || inv.status}
              </span>
            </div>
            <div className="muted">
              {inv.invoice_date || "—"} · {inv.nature_label || "—"}
            </div>
            <div>
              HT {euros(inv.total_ht_cents)} · TVA {euros(inv.total_tva_cents)} ·{" "}
              <strong>{euros(inv.total_ttc_cents)}</strong>
            </div>
          </Link>
        ))}
      </div>

      <table className="table-desktop">
        <thead>
          <tr>
            <th>Date</th>
            <th>Tiers</th>
            <th>Nature</th>
            <th>HT</th>
            <th>TVA</th>
            <th>TTC</th>
            <th>Statut</th>
          </tr>
        </thead>
        <tbody>
          {items.map((inv) => (
            <tr key={inv.id}>
              <td>
                <Link to={`/factures/${inv.id}`}>{inv.invoice_date || "—"}</Link>
              </td>
              <td>{inv.third_party_name || "—"}</td>
              <td>{inv.nature_label || "—"}</td>
              <td>{euros(inv.total_ht_cents)}</td>
              <td>{euros(inv.total_tva_cents)}</td>
              <td>{euros(inv.total_ttc_cents)}</td>
              <td>{m.status[inv.status as keyof typeof m.status] || inv.status}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <div className="totals-bar">
        <span>HT {euros(totals.ht_cents)}</span>
        <span>TVA {euros(totals.tva_cents)}</span>
        <span>TTC {euros(totals.ttc_cents)}</span>
      </div>
    </section>
  );
}
