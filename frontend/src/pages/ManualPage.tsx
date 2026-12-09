import { FormEvent, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, type Nature } from "../api/client";
import { t } from "../i18n/fr";

export default function ManualPage() {
  const m = t();
  const nav = useNavigate();
  const [natures, setNatures] = useState<Nature[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [form, setForm] = useState({
    direction: "produit",
    goods_or_services: "services",
    third_party_name: "",
    invoice_number: "",
    invoice_date: new Date().toISOString().slice(0, 10),
    payment_date: "",
    nature_id: "",
    rate_bp: 2000,
    base_ht_cents: 0,
    vat_cents: 0,
  });

  useEffect(() => {
    api.natures().then(setNatures);
  }, []);

  function onHtChange(ht: number) {
    const vat = Math.round((ht * form.rate_bp) / 10000);
    setForm({ ...form, base_ht_cents: ht, vat_cents: vat });
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      const inv = await api.createManual({
        direction: form.direction,
        goods_or_services: form.goods_or_services,
        third_party_name: form.third_party_name,
        invoice_number: form.invoice_number || null,
        invoice_date: form.invoice_date,
        payment_date: form.payment_date || null,
        nature_id: form.nature_id || null,
        vat_lines: [
          {
            rate_bp: form.rate_bp,
            base_ht_cents: form.base_ht_cents,
            vat_cents: form.vat_cents,
          },
        ],
      });
      nav(`/factures/${inv.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erreur");
    }
  }

  return (
    <section>
      <h2>{m.nav.manual}</h2>
      <p className="muted">
        Saisie rapide d&apos;une facture (ventes ou achats). Pour une vente de
        services, la date d&apos;encaissement est obligatoire avant validation.
      </p>
      <form className="form-grid" style={{ marginTop: 16 }} onSubmit={submit}>
        <label>
          Tiers
          <input
            required
            value={form.third_party_name}
            onChange={(e) => setForm({ ...form, third_party_name: e.target.value })}
          />
        </label>
        <label>
          Sens
          <select
            value={form.direction}
            onChange={(e) => setForm({ ...form, direction: e.target.value })}
          >
            <option value="produit">Produit (vente)</option>
            <option value="charge">Charge (achat)</option>
          </select>
        </label>
        <label>
          Type
          <select
            value={form.goods_or_services}
            onChange={(e) => setForm({ ...form, goods_or_services: e.target.value })}
          >
            <option value="services">Services</option>
            <option value="goods">Biens</option>
          </select>
        </label>
        <label>
          Date facture
          <input
            type="date"
            required
            value={form.invoice_date}
            onChange={(e) => setForm({ ...form, invoice_date: e.target.value })}
          />
        </label>
        <label>
          Date d&apos;encaissement
          <input
            type="date"
            value={form.payment_date}
            onChange={(e) => setForm({ ...form, payment_date: e.target.value })}
          />
        </label>
        <label>
          Nature
          <select
            value={form.nature_id}
            onChange={(e) => setForm({ ...form, nature_id: e.target.value })}
          >
            <option value="">—</option>
            {natures.map((n) => (
              <option key={n.id} value={n.id}>
                {n.label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Taux
          <select
            value={form.rate_bp}
            onChange={(e) => {
              const rate_bp = Number(e.target.value);
              const vat = Math.round((form.base_ht_cents * rate_bp) / 10000);
              setForm({ ...form, rate_bp, vat_cents: vat });
            }}
          >
            <option value={2000}>20 %</option>
            <option value={1000}>10 %</option>
            <option value={550}>5,5 %</option>
            <option value={210}>2,1 %</option>
            <option value={0}>0 %</option>
          </select>
        </label>
        <label>
          Montant HT (centimes)
          <input
            type="number"
            required
            value={form.base_ht_cents}
            onChange={(e) => onHtChange(Number(e.target.value))}
          />
        </label>
        <label>
          TVA (centimes)
          <input
            type="number"
            required
            value={form.vat_cents}
            onChange={(e) => setForm({ ...form, vat_cents: Number(e.target.value) })}
          />
        </label>
        {error && <p className="error">{error}</p>}
        <button className="btn btn-primary" type="submit">
          Créer
        </button>
      </form>
    </section>
  );
}
