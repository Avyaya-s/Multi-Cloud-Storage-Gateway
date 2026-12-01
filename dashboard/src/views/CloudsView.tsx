import { useState } from "react";
import { api } from "../api";
import type { GatewayData } from "../data";
import { displayName, ms, providerColor, regionLabel } from "../ui";
import { Badge, Sparkline, useToast } from "../components/Bits";

const ACTIONS = [
  { key: "scrub", title: "Quick scrub", body: "Checks every shard still exists and rebuilds missing ones from the others. No key needed." },
  { key: "deep", title: "Deep scrub", body: "Downloads every shard and verifies its SHA-256, catching silent corruption. Costs requests." },
  { key: "gc", title: "Clean up", body: "Deletes leftovers of deleted files and failed uploads that a cloud could not remove in time." },
] as const;

export function CloudsView({ data }: { data: GatewayData }) {
  const { providers, history, refresh } = data;
  const toast = useToast();
  const [running, setRunning] = useState<string | null>(null);

  const run = async (key: (typeof ACTIONS)[number]["key"]) => {
    setRunning(key);
    try {
      if (key === "gc") {
        const r = await api.gc();
        toast(`Cleanup removed ${r.objects_deleted + r.orphans_deleted} leftover objects` +
          (r.objects_kept + r.orphans_kept ? `, ${r.objects_kept + r.orphans_kept} kept for later` : ""), "ok");
      } else {
        const r = await api.scrub(key === "deep");
        toast(`${r.shards_checked} shards checked · ${r.repaired} repaired` +
          (r.unrepaired ? ` · ${r.unrepaired} pending` : "") + (r.unreachable ? ` · ${r.unreachable} unreachable` : ""),
          r.unrepaired ? "bad" : "ok");
      }
      await refresh();
    } catch (err) {
      toast(err instanceof Error ? err.message : String(err), "bad");
    } finally {
      setRunning(null);
    }
  };

  return (
    <div className="view">
      <header className="view-head">
        <div>
          <h1>Clouds</h1>
          <p className="quiet">Each cloud holds at most 2 of a segment's 6 shards, so any one can fail.</p>
        </div>
      </header>

      <section className="cloud-grid">
        {providers.map((p) => {
          const c = providerColor(p.name, providers);
          const bad = (p.shards.CORRUPT ?? 0) + (p.shards.MISSING ?? 0);
          return (
            <article key={p.name} className="cloud-card" style={{ ["--c" as string]: c }}>
              <header>
                <span className="cc-swatch" />
                <div>
                  <h2>{displayName(p.name)}</h2>
                  <p className="quiet small">{regionLabel(p)}</p>
                </div>
                <Badge tone={p.up ? "ok" : "bad"}>{p.up ? "online" : "offline"}</Badge>
              </header>
              <Sparkline data={history[p.name] ?? []} color={c} height={64} />
              <dl className="cc-stats">
                <div><dt>Shards held</dt><dd>{p.shards.STORED ?? 0}{bad ? <em> · {bad} to repair</em> : null}</dd></div>
                <div><dt>Ping</dt><dd className="mono">{ms(p.latency_ms)}</dd></div>
                <div><dt>Shard read</dt><dd className="mono">{ms(p.read_ms)}</dd></div>
                <div><dt>Jurisdiction</dt><dd>{p.jurisdiction === "IN" ? "India" : "Outside India"}</dd></div>
              </dl>
              <p className="cc-endpoint mono" title={p.endpoint}>{p.endpoint.replace(/^https?:\/\//, "")}</p>
            </article>
          );
        })}
      </section>

      <section className="panel">
        <div className="panel-head"><h2>Maintenance</h2><span className="quiet small">also runs automatically in the background</span></div>
        <div className="actions-grid">
          {ACTIONS.map((a) => (
            <div key={a.key} className="action-card">
              <h3>{a.title}</h3>
              <p className="quiet small">{a.body}</p>
              <button type="button" className="btn" disabled={running !== null} onClick={() => run(a.key)}>
                {running === a.key ? "Running…" : `Run ${a.title.toLowerCase()}`}
              </button>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
