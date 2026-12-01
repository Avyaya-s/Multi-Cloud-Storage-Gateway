import { formatBytes, type FileInfo } from "../api";
import type { GatewayData } from "../data";
import { describe, isNoise, timeOf, toneOf } from "../events";
import { go } from "../router";
import { ago, displayName, ms, policyLabel, providerColor, regionLabel, statusTone } from "../ui";
import { Badge, Sparkline } from "../components/Bits";

interface Props {
  data: GatewayData;
  onOpen: (f: FileInfo) => void;
  onUpload: () => void;
}

export function Overview({ data, onOpen, onUpload }: Props) {
  const { files, providers, events, history, names } = data;
  const total = files.reduce((s, f) => s + f.size, 0);
  const degraded = files.filter((f) => f.status === "DEGRADED").length;
  const up = providers.filter((p) => p.up).length;
  const indiaFiles = files.filter((f) => f.policy !== "any").length;
  const recent = events.filter((e) => !isNoise(e)).slice(0, 7);

  return (
    <div className="view">
      <header className="view-head">
        <div>
          <h1>Overview</h1>
          <p className="quiet">Your files, encrypted and striped across {providers.length || "your"} clouds.</p>
        </div>
        <button type="button" className="btn primary" onClick={onUpload}>Store a file</button>
      </header>

      <section className="kpis">
        <div className="kpi">
          <span className="kpi-label">Files</span>
          <span className="kpi-value">{files.length}</span>
          <span className="kpi-foot">{formatBytes(total)} of data</span>
        </div>
        <div className="kpi">
          <span className="kpi-label">Stored across clouds</span>
          <span className="kpi-value">{formatBytes(total * 1.5)}</span>
          <span className="kpi-foot">1.5× overhead, vs 3× for full copies</span>
        </div>
        <div className={`kpi ${up < providers.length ? "is-warn" : ""}`}>
          <span className="kpi-label">Clouds online</span>
          <span className="kpi-value">{up}<small>/{providers.length}</small></span>
          <span className="kpi-foot">{up === providers.length ? "every file fully protected" : "files still readable"}</span>
        </div>
        <div className={`kpi ${degraded ? "is-warn" : ""}`}>
          <span className="kpi-label">Needing repair</span>
          <span className="kpi-value">{degraded}</span>
          <span className="kpi-foot">{degraded ? "the scrubber will rebuild them" : "all files at 6/6"}</span>
        </div>
      </section>

      <section className="panel">
        <div className="panel-head">
          <h2>Clouds</h2>
          <button type="button" className="link-btn" onClick={() => go("/app/clouds")}>Details →</button>
        </div>
        <div className="cloud-row">
          {providers.map((p) => {
            const c = providerColor(p.name, providers);
            return (
              <div key={p.name} className="cloud-mini" style={{ ["--c" as string]: c }}>
                <div className="cm-top">
                  <span className="cm-name">{displayName(p.name)}</span>
                  <Badge tone={p.up ? "ok" : "bad"}>{p.up ? "online" : "offline"}</Badge>
                </div>
                <span className="cm-region">{regionLabel(p)}</span>
                <Sparkline data={history[p.name] ?? []} color={c} height={34} />
                <div className="cm-stats">
                  <span><b>{p.shards.STORED ?? 0}</b> shards</span>
                  <span className="mono">{ms(p.latency_ms)}</span>
                </div>
              </div>
            );
          })}
        </div>
      </section>

      <div className="two-col">
        <section className="panel">
          <div className="panel-head">
            <h2>Recent files</h2>
            <button type="button" className="link-btn" onClick={() => go("/app/files")}>All files →</button>
          </div>
          {files.length === 0 ? (
            <div className="empty-state">
              <p>No files yet.</p>
              <button type="button" className="btn" onClick={onUpload}>Store your first file</button>
            </div>
          ) : (
            <ul className="mini-list">
              {files.slice(0, 6).map((f) => (
                <li key={f.id}>
                  <button type="button" className="mini-row" onClick={() => onOpen(f)}>
                    <span className="mr-name">{f.name}</span>
                    <span className="mr-sub">{formatBytes(f.size)} · {policyLabel(f.policy)} · {ago(f.created_at)}</span>
                    <Badge tone={statusTone(f.status)}>{f.status.toLowerCase()}</Badge>
                  </button>
                </li>
              ))}
            </ul>
          )}
          {indiaFiles > 0 && <p className="quiet small panel-foot">{indiaFiles} file(s) under an India-residency policy.</p>}
        </section>

        <section className="panel">
          <div className="panel-head">
            <h2>Recent activity</h2>
            <button type="button" className="link-btn" onClick={() => go("/app/activity")}>All →</button>
          </div>
          {recent.length === 0 ? <p className="quiet">Nothing has happened yet.</p> : (
            <ol className="feed">
              {recent.map((e) => (
                <li key={e.id} className={toneOf(e)}>
                  <span className="feed-dot" />
                  <span className="feed-text">{describe(e, names)}</span>
                  <time className="mono">{timeOf(e.ts)}</time>
                </li>
              ))}
            </ol>
          )}
        </section>
      </div>
    </div>
  );
}
