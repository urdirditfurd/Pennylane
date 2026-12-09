import { useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { t } from "../i18n/fr";

export default function CapturePage() {
  const m = t();
  const nav = useNavigate();
  const cameraRef = useRef<HTMLInputElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const [drag, setDrag] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleFiles(files: FileList | File[] | null, source: "upload" | "photo") {
    if (!files || files.length === 0) return;
    setBusy(true);
    setMessage(null);
    try {
      const res = await api.upload(files, source);
      setMessage(res.message);
      setTimeout(() => nav("/review"), 600);
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Échec import");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="hero-capture">
      <h1>{m.appName}</h1>
      <p>{m.tagline}</p>

      <div className="cta-stack">
        <button
          className="btn btn-primary"
          type="button"
          disabled={busy}
          onClick={() => cameraRef.current?.click()}
        >
          {m.capture.photo}
        </button>
        <button
          className="btn btn-secondary"
          type="button"
          disabled={busy}
          onClick={() => fileRef.current?.click()}
        >
          {m.capture.import}
        </button>
      </div>

      <div
        className={`dropzone${drag ? " dragover" : ""}`}
        onDragOver={(e) => {
          e.preventDefault();
          setDrag(true);
        }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDrag(false);
          void handleFiles(e.dataTransfer.files, "upload");
        }}
      >
        <strong>{m.capture.drop}</strong>
        <div>{m.capture.dropHint}</div>
      </div>

      {message && <p className="muted">{message}</p>}

      <input
        ref={cameraRef}
        type="file"
        accept="image/*"
        capture="environment"
        hidden
        onChange={(e) => void handleFiles(e.target.files, "photo")}
      />
      <input
        ref={fileRef}
        type="file"
        accept="image/*,.pdf,.heic"
        multiple
        hidden
        onChange={(e) => void handleFiles(e.target.files, "upload")}
      />
    </section>
  );
}
