import { useMemo, useState } from "react";
import { api, formatBytes, type FileInfo } from "../api";
import type { GatewayData } from "../data";
import { ago, policyLabel, statusTone } from "../ui";
import { Badge, useToast } from "../components/Bits";

interface Props {
  data: GatewayData;
  onOpen: (f: FileInfo) => void;
  onUpload: () => void;
}

export function FilesView({ data, onOpen, onUpload }: Props) {
  const { files, refresh } = data;
  const toast = useToast();
  const [query, setQuery] = useState("");
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [confirming, setConfirming] = useState(false);
  const [deleting, setDeleting] = useState<number | null>(null);

  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    return q ? files.filter((f) => f.name.toLowerCase().includes(q)) : files;
  }, [files, query]);
  // Forget selections of files that no longer exist.
  const selected = shown.filter((f) => picked.has(f.id));
  const allOn = shown.length > 0 && selected.length === shown.length;

  const toggle = (id: string) =>
    setPicked((s) => {
      const n = new Set(s);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });
  const toggleAll = () => setPicked(allOn ? new Set() : new Set(shown.map((f) => f.id)));

  const deleteSelected = async () => {
    const targets = [...selected];
    let failed = 0;
    setDeleting(0);
    for (const [i, f] of targets.entries()) {
      try {
        await api.remove(f.id);
      } catch {
        failed++;
      }
      setDeleting(i + 1);
    }
    setDeleting(null);
    setConfirming(false);
    setPicked(new Set());
    await refresh();
    toast(failed ? `Deleted ${targets.length - failed}, ${failed} failed` : `Deleted ${targets.length} file(s)`,
      failed ? "bad" : "ok");
  };

  return (
    <div className="view">
      <header className="view-head">
        <div>
          <h1>Files</h1>
          <p className="quiet">{files.length} stored · click a file to see its stripe map</p>
        </div>
        <button type="button" className="btn primary" onClick={onUpload}>Store a file</button>
      </header>

      <div className="toolbar">
        <input className="search" type="search" placeholder="Search files…" value={query}
          onChange={(e) => setQuery(e.target.value)} aria-label="Search files" />
        {selected.length > 0 && (
          <div className="bulk" role="region" aria-label="Selection actions">
            {confirming ? (
              <>
                <span>
                  {deleting === null
                    ? `Delete ${selected.length} file(s) from every cloud?`
                    : `Deleting ${deleting}/${selected.length}…`}
                </span>
                <button type="button" className="btn ghost sm" onClick={() => setConfirming(false)} disabled={deleting !== null}>Cancel</button>
                <button type="button" className="btn danger-solid sm" onClick={deleteSelected} disabled={deleting !== null}>Delete</button>
              </>
            ) : (
              <>
                <span><b>{selected.length}</b> selected</span>
                <button type="button" className="btn ghost sm" onClick={() => setPicked(new Set())}>Clear</button>
                <button type="button" className="btn danger sm" onClick={() => setConfirming(true)}>Delete selected</button>
              </>
            )}
          </div>
        )}
      </div>

      <div className="table-card">
        <table className="table">
          <thead>
            <tr>
              <th className="col-check">
                <input type="checkbox" checked={allOn} onChange={toggleAll} aria-label="Select all files"
                  disabled={!shown.length} />
              </th>
              <th>Name</th>
              <th className="num-col">Size</th>
              <th>Residency</th>
              <th>Status</th>
              <th className="num-col">Stored</th>
            </tr>
          </thead>
          <tbody>
            {shown.length === 0 ? (
              <tr><td colSpan={6} className="table-empty">
                {files.length ? "No files match your search." : (
                  <>No files yet. <button type="button" className="link-btn" onClick={onUpload}>Store one</button></>
                )}
              </td></tr>
            ) : shown.map((f) => (
              <tr key={f.id} className={picked.has(f.id) ? "is-picked" : ""} onClick={() => onOpen(f)}>
                <td className="col-check" onClick={(e) => e.stopPropagation()}>
                  <input type="checkbox" checked={picked.has(f.id)} onChange={() => toggle(f.id)}
                    aria-label={`Select ${f.name}`} />
                </td>
                <td><span className="cell-name" title={f.name}>{f.name}</span></td>
                <td className="num-col mono">{formatBytes(f.size)}</td>
                <td><span className={`pill ${f.policy === "any" ? "" : "pill-in"}`}>{policyLabel(f.policy)}</span></td>
                <td><Badge tone={statusTone(f.status)}>{f.status.toLowerCase()}</Badge></td>
                <td className="num-col quiet">{ago(f.created_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
