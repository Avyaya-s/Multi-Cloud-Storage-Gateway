import { useEffect, useRef, useState, type DragEvent } from "react";
import { api, formatBytes, type FileInfo } from "../api";
import { POLICIES } from "../ui";

interface Props {
  open: boolean;
  onClose: () => void;
  onUploaded: (f: FileInfo) => void;
}

export function UploadDialog({ open, onClose, onUploaded }: Props) {
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [policy, setPolicy] = useState("any");
  const [progress, setProgress] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [over, setOver] = useState(false);
  const busy = progress !== null;

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && !busy && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, busy, onClose]);

  useEffect(() => {
    if (open) {
      setFile(null);
      setError(null);
      setProgress(null);
    }
  }, [open]);

  if (!open) return null;

  const pick = (f?: File) => {
    if (f) {
      setFile(f);
      setError(null);
    }
  };
  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setOver(false);
    pick(e.dataTransfer.files[0]);
  };

  const upload = async () => {
    if (!file) return;
    setError(null);
    setProgress(0);
    try {
      const stored = await api.upload(file, policy, setProgress);
      onUploaded(stored);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setProgress(null);
    }
  };

  return (
    <div className="overlay" onMouseDown={(e) => e.target === e.currentTarget && !busy && onClose()}>
      <div className="dialog" role="dialog" aria-modal="true" aria-labelledby="upload-title">
        <header className="dialog-head">
          <h2 id="upload-title">Store a file</h2>
          <button type="button" className="icon-btn" onClick={onClose} disabled={busy} aria-label="Close">×</button>
        </header>

        <input ref={input} type="file" hidden onChange={(e) => pick(e.target.files?.[0])} />
        <button type="button" className={`dropzone ${over ? "is-over" : ""} ${file ? "has-file" : ""}`}
          onClick={() => input.current?.click()} disabled={busy}
          onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={onDrop}>
          {file ? (
            <>
              <span className="dz-name">{file.name}</span>
              <span className="dz-sub">{formatBytes(file.size)} · click to choose another</span>
            </>
          ) : (
            <>
              <span className="dz-icon" aria-hidden>
                <i /><i /><i />
              </span>
              <span className="dz-name">Drop a file here, or click to browse</span>
              <span className="dz-sub">Any type. Encrypted on this gateway before anything leaves it.</span>
            </>
          )}
        </button>

        <fieldset className="policy-pick" disabled={busy}>
          <legend>Where may its shards live?</legend>
          {POLICIES.map((p) => (
            <label key={p.value} className={`policy-card ${policy === p.value ? "is-on" : ""}`}>
              <input type="radio" name="policy" value={p.value} checked={policy === p.value}
                onChange={() => setPolicy(p.value)} />
              <span className="pc-title">{p.label}</span>
              <span className="pc-hint">{p.hint}</span>
            </label>
          ))}
        </fieldset>

        {busy && (
          <div className="upload-progress">
            <div className="progress"><span style={{ width: `${Math.round(progress! * 100)}%` }} /></div>
            <span className="quiet small">
              {progress! < 1 ? `Sending to gateway… ${Math.round(progress! * 100)}%` : "Encrypting, striping and uploading to your clouds…"}
            </span>
          </div>
        )}
        {error && <p className="error">{error}</p>}

        <footer className="dialog-actions">
          <button type="button" className="btn ghost" onClick={onClose} disabled={busy}>Cancel</button>
          <button type="button" className="btn primary" onClick={upload} disabled={!file || busy}>
            {busy ? "Storing…" : "Store file"}
          </button>
        </footer>
      </div>
    </div>
  );
}
