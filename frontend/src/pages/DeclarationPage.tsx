import { FormEvent, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  api,
  euros,
  type Declaration,
  type DeclarationLine,
  type PeriodOption,
} from "../api/client";
import { t } from "../i18n/fr";

export default function DeclarationPage() {
  const m = t();
  const now = new Date();
  const [year, setYear] = useState(now.getFullYear());
  const [periods, setPeriods] = useState<PeriodOption[]>([]);
  const [period, setPeriod] = useState("");
  const [decl, setDecl] = useState<Declaration | null>(null);
  const [selected, setSelected] = useState<DeclarationLine | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [unlockOpen, setUnlockOpen] = useState(false);
  const [reason, setReason] = useState("");

  useEffect(() => {
    api.declarationPeriods(year).then((list) => {
      setPeriods(list);
      const current = `${year}-${String(now.getMonth() + 1).padStart(2, "0")}`;
      const pick =
        list.find((p) => p.label === current)?.label ||
        list.find((p) => !p.declared)?.label ||
        list[0]?.label ||
        "";
      setPeriod(pick);
    });
  }, [year]);

  useEffect(() => {
    if (!period) return;
    setBusy(true);
    setError(null);
    setSelected(null);
    api
      .getDeclaration(period)
      .then(setDecl)
      .catch((e) => setError(String(e)))
      .finally(() => setBusy(false));
  }, [period]);

  async function onDeclare() {
    if (!period) return;
    if (
      !window.confirm(
        "Marquer cette période comme déclarée ? Les factures seront verrouillées."
      )
    ) {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      setDecl(await api.declarePeriod(period));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function onUnlock(e: FormEvent) {
    e.preventDefault();
    if (!period || reason.trim().length < 3) return;
    setBusy(true);
    try {
      await api.unlockPeriod(period, reason.trim());
      setUnlockOpen(false);
      setReason("");
      setDecl(await api.getDeclaration(period));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section>
      <h2>{m.declaration.title}</h2>
      <p className="muted">
        Préparation de la CA3 — montants en centimes, traçabilité facture par
        facture.
      </p>

      <div className="filters" style={{ marginTop: 12 }}>
        <label style={{ minWidth: 120 }}>
          Année
          <select
            value={year}
            onChange={(e) => setYear(Number(e.target.value))}
          >
            {Array.from({ length: 6 }, (_, i) => now.getFullYear() - 3 + i)
              .reverse()
              .map((y) => (
                <option key={y} value={y}>
                  {y}
                </option>
              ))}
          </select>
        </label>
        <label style={{ minWidth: 180 }}>
          {m.declaration.period}
          <select value={period} onChange={(e) => setPeriod(e.target.value)}>
            {periods.map((p) => (
              <option key={p.label} value={p.label}>
                {p.label}
                {p.declared ? " (déclarée)" : ""}
              </option>
            ))}
          </select>
        </label>
      </div>

      {decl && (
        <>
          <p className="pill warn" style={{ marginBottom: 8 }}>
            {decl.line_numbers_warning}
          </p>
          {decl.alerts.map((a) => (
            <p key={a} className="error">
              {a}
            </p>
          ))}
          {decl.to_review_count > 0 && (
            <p className="error">
              {decl.to_review_count} pièce(s) encore « À vérifier » sur la
              période —{" "}
              <Link to="/review">voir la file</Link>.
            </p>
          )}

          <div className="row" style={{ margin: "12px 0", gap: 10 }}>
            <span className={`pill ${decl.status === "declared" ? "ok" : "warn"}`}>
              {decl.status === "declared" ? "Déclarée" : "Brouillon"}
            </span>
            <span className="muted">
              {decl.period_start} → {decl.period_end}
            </span>
          </div>

          <table className="table-desktop" style={{ display: "table", width: "100%" }}>
            <thead>
              <tr>
                <th>Ligne</th>
                <th>Libellé</th>
                <th>Montant</th>
              </tr>
            </thead>
            <tbody>
              {decl.lines.map((line) => (
                <tr
                  key={line.code}
                  style={{ cursor: line.contributions.length ? "pointer" : "default" }}
                  onClick={() =>
                    line.contributions.length ? setSelected(line) : setSelected(null)
                  }
                >
                  <td>
                    <strong>{line.form_line}</strong>
                  </td>
                  <td>{line.label}</td>
                  <td>{euros(line.amount_cents)}</td>
                </tr>
              ))}
            </tbody>
          </table>

          <div className="totals-bar" style={{ position: "static", marginTop: 16 }}>
            {decl.net_cents >= 0 ? (
              <span>
                {m.declaration.netDue} {euros(decl.net_cents)}
              </span>
            ) : (
              <span>
                {m.declaration.netCredit} {euros(-decl.net_cents)}
              </span>
            )}
          </div>

          {selected && (
            <div className="invoice-card" style={{ marginTop: 16 }}>
              <strong>
                {m.declaration.trace} — ligne {selected.form_line}
              </strong>
              <div className="card-list" style={{ marginTop: 8 }}>
                {selected.contributions.map((c) => (
                  <Link
                    key={`${c.invoice_id}-${c.amount_cents}`}
                    to={`/factures/${c.invoice_id}`}
                    className="muted"
                    style={{ display: "block" }}
                  >
                    {c.third_party_name || "Tiers"} · {c.invoice_number || "—"} ·{" "}
                    {euros(c.amount_cents)}
                  </Link>
                ))}
              </div>
            </div>
          )}

          <div className="row" style={{ marginTop: 20 }}>
            {decl.status !== "declared" ? (
              <button
                className="btn btn-accent"
                type="button"
                disabled={busy || decl.to_review_count > 0}
                onClick={() => void onDeclare()}
              >
                {m.declaration.declare}
              </button>
            ) : (
              <button
                className="btn btn-secondary"
                type="button"
                disabled={busy}
                onClick={() => setUnlockOpen(true)}
              >
                {m.declaration.unlock}
              </button>
            )}
          </div>

          <div style={{ marginTop: 20 }}>
            <h3>{m.declaration.exports}</h3>
            <div className="row" style={{ marginTop: 8 }}>
              {(["pdf", "csv", "xlsx", "zip"] as const).map((kind) => (
                <a
                  key={kind}
                  className="btn btn-secondary"
                  style={{ padding: "10px 14px", fontSize: "0.85rem" }}
                  href={api.exportUrl(period, kind)}
                >
                  {kind.toUpperCase()}
                </a>
              ))}
            </div>
          </div>

          {unlockOpen && (
            <form className="form-grid invoice-card" style={{ marginTop: 16 }} onSubmit={onUnlock}>
              <label>
                {m.declaration.unlockReason}
                <textarea
                  required
                  minLength={3}
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  rows={3}
                />
              </label>
              <div className="row">
                <button className="btn btn-accent" type="submit" disabled={busy}>
                  Confirmer le déverrouillage
                </button>
                <button
                  className="btn btn-secondary"
                  type="button"
                  onClick={() => setUnlockOpen(false)}
                >
                  Annuler
                </button>
              </div>
            </form>
          )}
        </>
      )}

      {error && <p className="error">{error}</p>}
      {busy && !decl && <p className="muted">Calcul…</p>}
    </section>
  );
}
