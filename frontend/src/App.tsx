import { useEffect, useState } from "react";
import { NavLink, Navigate, Route, Routes } from "react-router-dom";
import { api, type User } from "./api/client";
import { t } from "./i18n/fr";
import CapturePage from "./pages/CapturePage";
import DeclarationPage from "./pages/DeclarationPage";
import InvoiceDetailPage from "./pages/InvoiceDetailPage";
import LoginPage from "./pages/LoginPage";
import ManualPage from "./pages/ManualPage";
import ReviewPage from "./pages/ReviewPage";
import SettingsPage from "./pages/SettingsPage";
import TrackingPage from "./pages/TrackingPage";

export default function App() {
  const messages = t();
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [disclaimer, setDisclaimer] = useState(messages.disclaimer);

  useEffect(() => {
    api
      .health()
      .then((h) => setDisclaimer(h.disclaimer))
      .catch(() => undefined);
    api
      .me()
      .then(setUser)
      .catch(() => setUser(null))
      .finally(() => setLoading(false));
  }, []);

  if (loading) {
    return (
      <div className="login-page">
        <p className="muted">Chargement…</p>
      </div>
    );
  }

  if (!user) {
    return <LoginPage onLogin={setUser} />;
  }

  if (user.must_change_password) {
    return (
      <>
        <div className="disclaimer">
          Mot de passe d&apos;exemple détecté — changez-le avant de continuer.
        </div>
        <div className="app-shell">
          <header className="topbar">
            <div className="brand">{messages.appName}</div>
            <button
              className="btn btn-secondary"
              type="button"
              style={{ padding: "8px 14px", fontSize: "0.85rem" }}
              onClick={async () => {
                await api.logout();
                setUser(null);
              }}
            >
              {messages.auth.logout}
            </button>
          </header>
          <Routes>
            <Route path="/parametres" element={<SettingsPage />} />
            <Route path="*" element={<Navigate to="/parametres" replace />} />
          </Routes>
        </div>
      </>
    );
  }

  return (
    <>
      <div className="disclaimer">{disclaimer}</div>
      <div className="app-shell">
        <header className="topbar">
          <div className="brand">{messages.appName}</div>
          <button
            className="btn btn-secondary"
            type="button"
            style={{ padding: "8px 14px", fontSize: "0.85rem" }}
            onClick={async () => {
              await api.logout();
              setUser(null);
            }}
          >
            {messages.auth.logout}
          </button>
        </header>

        <Routes>
          <Route path="/" element={<CapturePage />} />
          <Route path="/review" element={<ReviewPage />} />
          <Route path="/suivi" element={<TrackingPage />} />
          <Route path="/declaration" element={<DeclarationPage />} />
          <Route path="/saisie" element={<ManualPage />} />
          <Route path="/parametres" element={<SettingsPage />} />
          <Route path="/factures/:id" element={<InvoiceDetailPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </div>

      <nav className="nav-bottom">
        <NavLink to="/" end>
          {messages.nav.capture}
        </NavLink>
        <NavLink to="/review">{messages.nav.review}</NavLink>
        <NavLink to="/suivi">{messages.nav.list}</NavLink>
        <NavLink to="/declaration">{messages.nav.declaration}</NavLink>
        <NavLink to="/saisie">{messages.nav.manual}</NavLink>
        <NavLink to="/parametres">{messages.nav.settings}</NavLink>
      </nav>
    </>
  );
}
