import { FormEvent, useState } from "react";
import { api, type User } from "../api/client";
import { t } from "../i18n/fr";

type Props = { onLogin: (user: User) => void };

export default function LoginPage({ onLogin }: Props) {
  const m = t();
  // Pas de credentials préremplis dans le bundle (sécurité production)
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [totp, setTotp] = useState("");
  const [needTotp, setNeedTotp] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const user = await api.login(email, password, totp || undefined);
      onLogin(user);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Erreur";
      if (msg.includes("2FA")) setNeedTotp(true);
      setError(msg);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="login-page">
      <form className="login-box" onSubmit={submit}>
        <h1>{m.appName}</h1>
        <p className="muted">{m.tagline}</p>
        <label>
          {m.auth.email}
          <input
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
            autoComplete="username"
          />
        </label>
        <label>
          {m.auth.password}
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
            autoComplete="current-password"
          />
        </label>
        {needTotp && (
          <label>
            {m.auth.totp}
            <input
              inputMode="numeric"
              value={totp}
              onChange={(e) => setTotp(e.target.value)}
              placeholder="000000"
            />
          </label>
        )}
        {error && <p className="error">{error}</p>}
        <button className="btn btn-primary" type="submit" disabled={busy}>
          {m.auth.login}
        </button>
      </form>
    </div>
  );
}
