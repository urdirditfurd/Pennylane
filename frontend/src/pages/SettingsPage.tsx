import { FormEvent, useEffect, useState } from "react";
import { api, type VatSettings } from "../api/client";
import { t } from "../i18n/fr";

const REGIMES = [
  { value: "reel_normal_mensuel", label: "Réel normal mensuel" },
  { value: "reel_normal_trimestriel", label: "Réel normal trimestriel" },
  { value: "reel_simplifie", label: "Réel simplifié (CA12 prioritaire)" },
];

export default function SettingsPage() {
  const m = t();
  const [settings, setSettings] = useState<VatSettings | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [passwordMessage, setPasswordMessage] = useState<string | null>(null);

  useEffect(() => {
    api.getVatSettings().then(setSettings);
  }, []);

  async function save(e: FormEvent) {
    e.preventDefault();
    if (!settings) return;
    const updated = await api.patchVatSettings({
      regime: settings.regime,
      confidence_threshold: settings.confidence_threshold,
      asset_threshold_cents: settings.asset_threshold_cents,
      require_manual_validation: settings.require_manual_validation,
      franchise_base: settings.franchise_base,
      activity_start: settings.activity_start,
    });
    setSettings(updated);
    setMessage("Paramètres enregistrés");
  }

  async function changePassword(e: FormEvent) {
    e.preventDefault();
    setPasswordMessage(null);
    if (newPassword !== confirmPassword) {
      setPasswordMessage("La confirmation ne correspond pas");
      return;
    }
    if (newPassword.length < 12 || newPassword.length > 72) {
      setPasswordMessage("Entre 12 et 72 caractères");
      return;
    }
    try {
      const res = await api.changePassword(currentPassword, newPassword);
      setPasswordMessage(res.message);
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
      window.location.href = "/login";
    } catch (err) {
      setPasswordMessage(err instanceof Error ? err.message : "Échec");
    }
  }

  if (!settings) return <p className="muted">Chargement…</p>;

  return (
    <section>
      <h2>{m.nav.settings}</h2>
      <form className="form-grid" style={{ marginTop: 16 }} onSubmit={save}>
        <label>
          {m.settings.regime}
          <select
            value={settings.regime}
            onChange={(e) => setSettings({ ...settings, regime: e.target.value })}
          >
            {REGIMES.map((r) => (
              <option key={r.value} value={r.value}>
                {r.label}
              </option>
            ))}
          </select>
        </label>
        <p className="muted">
          Priorité déclarations : {settings.declaration_priority.join(" → ")}
        </p>
        <p className="muted">
          Option TVA sur les débits : désactivée (TVA sur encaissements pour les
          prestations de services).
        </p>
        <label>
          {m.settings.threshold}
          <input
            type="number"
            step="0.01"
            min={0}
            max={1}
            value={settings.confidence_threshold}
            onChange={(e) =>
              setSettings({
                ...settings,
                confidence_threshold: Number(e.target.value),
              })
            }
          />
        </label>
        <label>
          {m.settings.asset}
          <input
            type="number"
            value={settings.asset_threshold_cents}
            onChange={(e) =>
              setSettings({
                ...settings,
                asset_threshold_cents: Number(e.target.value),
              })
            }
          />
        </label>
        <label className="row">
          <input
            type="checkbox"
            checked={settings.require_manual_validation}
            onChange={(e) =>
              setSettings({
                ...settings,
                require_manual_validation: e.target.checked,
              })
            }
          />
          {m.settings.manualOnly}
        </label>
        <label className="row">
          <input
            type="checkbox"
            checked={settings.franchise_base}
            onChange={(e) =>
              setSettings({ ...settings, franchise_base: e.target.checked })
            }
          />
          Franchise en base (suivi seul, sans TVA collectée)
        </label>
        {message && <p className="muted">{message}</p>}
        <button className="btn btn-primary" type="submit">
          Enregistrer
        </button>
      </form>

      <h3 style={{ marginTop: 32 }}>{m.settings.password}</h3>
      <form className="form-grid" style={{ marginTop: 12 }} onSubmit={changePassword}>
        <label>
          {m.settings.currentPassword}
          <input
            type="password"
            autoComplete="current-password"
            value={currentPassword}
            onChange={(e) => setCurrentPassword(e.target.value)}
            required
          />
        </label>
        <label>
          {m.settings.newPassword}
          <input
            type="password"
            autoComplete="new-password"
            value={newPassword}
            onChange={(e) => setNewPassword(e.target.value)}
            minLength={12}
            maxLength={72}
            required
          />
        </label>
        <label>
          {m.settings.confirmPassword}
          <input
            type="password"
            autoComplete="new-password"
            value={confirmPassword}
            onChange={(e) => setConfirmPassword(e.target.value)}
            minLength={12}
            maxLength={72}
            required
          />
        </label>
        {passwordMessage && <p className="muted">{passwordMessage}</p>}
        <button className="btn btn-primary" type="submit">
          {m.settings.changePassword}
        </button>
      </form>
    </section>
  );
}
