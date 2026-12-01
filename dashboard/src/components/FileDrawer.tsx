import { useCallback, useEffect, useState } from "react";
import { api, formatBytes, type FileInfo, type Placement, type Provider } from "../api";
import { usePoll } from "../hooks";
import { ago, policyLabel, statusTone } from "../ui";
import { Badge, useToast } from "./Bits";
import { K, StripeLegend, StripeMap, stripeStats } from "./StripeMap";

interface Props {
  file: FileInfo | null;
  providers: Provider[];
  onClose: () => void;
  onDeleted: () => void;
}

export function FileDrawer({ file, providers, onClose, onDeleted }: Props) {
  const [placement, setPlacement] = useState<Placement | null>(null);
  const [deleting, setDeleting] = useState(false);
  const toast = useToast();
  const id = file?.id ?? null;

  const load = useCallback(async () => {
    if (!id) return;
    const p = await api.placement(id).catch(() => null);
    setPlacement((cur) => (id === p?.file_id ? p : cur));
  }, [id]);

  useEffect(() => {
    setPlacement(null);
    setDeleting(false);
    load();
  }, [load]);
  usePoll(load, 3000);

  useEffect(() => {
    if (!file) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [file, onClose]);

  if (!file) return null;
  const stats = stripeStats(placement, providers);
  const rebuildable = stats.readable >= K;

  const remove = async () => {
    if (!confirm(`Delete "${file.name}"? Its shards are removed from every cloud.`)) return;
    setDeleting(true);
    try {
      await api.remove(file.id);
      toast(`Deleted ${file.name}`, "ok");
      onDeleted();
    } catch (err) {
      toast(err instanceof Error ? err.message : String(err), "bad");
      setDeleting(false);
    }
  };

  return (
    <div className="overlay drawer-overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <aside className="drawer" role="dialog" aria-modal="true" aria-labelledby="drawer-title">
        <header className="drawer-head">
          <div className="drawer-title-wrap">
            <p className="eyebrow">File</p>
            <h2 id="drawer-title" className="drawer-title" title={file.name}>{file.name}</h2>
          </div>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close">×</button>
        </header>

        <dl className="facts">
          <div><dt>Status</dt><dd><Badge tone={statusTone(file.status)}>{file.status.toLowerCase()}</Badge></dd></div>
          <div><dt>Size</dt><dd className="mono">{formatBytes(file.size)}</dd></div>
          <div><dt>Policy</dt><dd>{policyLabel(file.policy)}</dd></div>
          <div><dt>Stored</dt><dd>{ago(file.created_at)}</dd></div>
        </dl>

        <div className="verdicts">
          <div className={`verdict ${rebuildable ? "ok" : "bad"}`}>
            <span className="v-num">{stats.readable}<small>/6</small></span>
            <span className="v-label">{rebuildable ? "shards readable right now: rebuildable" : "fewer than 4 readable: not rebuildable now"}</span>
          </div>
          <div className={`verdict ${stats.india >= K ? "ok" : "muted"}`}>
            <span className="v-num">{stats.india}<small>/6</small></span>
            <span className="v-label">{stats.india >= K ? "shards in India: recoverable in India" : "shards in India (fewest per segment)"}</span>
          </div>
        </div>

        <section className="drawer-section">
          <div className="section-title">
            <h3>Stripe map</h3>
            <span className="quiet small" title="Segment size adapts to the file: 16 MB pieces above 64 MB, else 4 MB">
              {file.segment_count ?? 0} × {formatBytes(file.segment_size)} segments · 6 shards each
            </span>
          </div>
          <StripeMap placement={placement} providers={providers} />
          <StripeLegend providers={providers} />
          <p className="quiet small">
            Each row is one segment of the file. Any 4 of its 6 shards rebuild it, and no cloud holds more
            than 2, so losing a whole cloud loses nothing. Hover a shard to see the random name the cloud sees.
          </p>
        </section>

        <footer className="drawer-actions">
          <a className={`btn primary ${rebuildable ? "" : "is-disabled"}`} href={api.downloadUrl(file.id)} download>Download</a>
          <button type="button" className="btn danger" onClick={remove} disabled={deleting}>
            {deleting ? "Deleting…" : "Delete"}
          </button>
        </footer>
      </aside>
    </div>
  );
}
