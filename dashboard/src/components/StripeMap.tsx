import { formatBytes, type Placement, type Provider, type Shard } from "../api";
import { displayName, providerColor } from "../ui";

export const K = 4; // any 4 of the 6 shards rebuild a segment

export interface StripeStats {
  readable: number; // fewest readable shards in any segment
  india: number; // fewest stored-in-India shards in any segment
}

export function stripeStats(placement: Placement | null, providers: Provider[]): StripeStats {
  const byName = new Map(providers.map((p) => [p.name, p]));
  const segs = placement?.segments ?? [];
  if (!segs.length) return { readable: 0, india: 0 };
  const up = (s: Shard) => !!s.provider && (byName.get(s.provider)?.up ?? false);
  const india = (s: Shard) => !!s.provider && byName.get(s.provider)?.jurisdiction === "IN";
  return {
    readable: Math.min(...segs.map((g) => g.shards.filter((s) => s.status === "STORED" && up(s)).length)),
    india: Math.min(...segs.map((g) => g.shards.filter((s) => s.status === "STORED" && india(s)).length)),
  };
}

export function StripeMap({ placement, providers }: { placement: Placement | null; providers: Provider[] }) {
  if (!placement) return <div className="stripes-loading">Loading placement…</div>;
  const byName = new Map(providers.map((p) => [p.name, p]));
  const up = (s: Shard) => !!s.provider && (byName.get(s.provider)?.up ?? false);
  return (
    <div className="stripes" role="table" aria-label="Where each shard is stored">
      <div className="stripe-row head" role="row">
        <span />
        <div className="stripe">
          {["data", "data", "data", "data", "parity", "parity"].map((t, i) => <span key={i} className="col-label">{t}</span>)}
        </div>
      </div>
      {placement.segments.map((seg) => (
        <div key={seg.seg_index} className="stripe-row" role="row">
          <span className="seg-no mono" role="rowheader">{String(seg.seg_index + 1).padStart(2, "0")}</span>
          <div className="stripe" role="cell">
            {seg.shards.map((s) => {
              const state = s.status !== "STORED" ? s.status.toLowerCase() : up(s) ? "" : "offline";
              return (
                <span key={s.shard_index}
                  className={`bar ${state} ${s.shard_index >= K ? "parity" : ""}`}
                  style={{ ["--c" as string]: providerColor(s.provider, providers) }}
                  title={`${s.shard_index < K ? "Data" : "Parity"} shard ${s.shard_index} on ${displayName(s.provider)} (${s.status.toLowerCase()})\nCloud sees only: ${s.object_key}\n${formatBytes(s.size)}`} />
              );
            })}
          </div>
        </div>
      ))}
    </div>
  );
}

export function StripeLegend({ providers }: { providers: Provider[] }) {
  return (
    <div className="legend">
      {providers.map((p) => (
        <span key={p.name}><i style={{ background: providerColor(p.name, providers) }} />{displayName(p.name)}</span>
      ))}
      <span><i className="l-parity" />parity</span>
      <span><i className="l-missing" />missing</span>
      <span><i className="l-corrupt" />corrupt</span>
    </div>
  );
}
