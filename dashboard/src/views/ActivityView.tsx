import { useState } from "react";
import type { GatewayData } from "../data";
import { describe, isMaintenance, isNoise, timeOf, toneOf } from "../events";

const FILTERS = [
  { key: "all", label: "All" },
  { key: "problems", label: "Problems & repairs" },
  { key: "files", label: "Files" },
  { key: "maintenance", label: "Maintenance" },
] as const;

export function ActivityView({ data }: { data: GatewayData }) {
  const { events, names } = data;
  const [filter, setFilter] = useState<(typeof FILTERS)[number]["key"]>("all");
  const [showRoutine, setShowRoutine] = useState(false);

  const shown = events.filter((e) => {
    if (!showRoutine && isNoise(e)) return false;
    if (filter === "problems") return ["warn", "bad"].includes(toneOf(e)) || e.type === "REPAIR" || e.type === "FILE_HEALED";
    if (filter === "files") return ["UPLOAD", "DELETE", "ROLLBACK"].includes(e.type);
    if (filter === "maintenance") return isMaintenance(e);
    return true;
  });

  // Group by day.
  const groups = new Map<string, typeof shown>();
  for (const e of shown) {
    const day = new Date(e.ts).toLocaleDateString([], { weekday: "long", day: "numeric", month: "short" });
    groups.set(day, [...(groups.get(day) ?? []), e]);
  }

  return (
    <div className="view">
      <header className="view-head">
        <div>
          <h1>Activity</h1>
          <p className="quiet">Everything the gateway did, newest first.</p>
        </div>
      </header>
      <div className="toolbar">
        <div className="chips-row" role="tablist">
          {FILTERS.map((f) => (
            <button key={f.key} type="button" role="tab" aria-selected={filter === f.key}
              className={`chip-btn ${filter === f.key ? "is-on" : ""}`} onClick={() => setFilter(f.key)}>{f.label}</button>
          ))}
        </div>
        <label className="check-label">
          <input type="checkbox" checked={showRoutine} onChange={(e) => setShowRoutine(e.target.checked)} />
          Show routine checks that found nothing
        </label>
      </div>

      {shown.length === 0 ? <p className="quiet">Nothing to show.</p> : (
        [...groups.entries()].map(([day, list]) => (
          <section key={day} className="panel day">
            <h2 className="day-title">{day}</h2>
            <ol className="feed">
              {list.map((e) => (
                <li key={e.id} className={toneOf(e)}>
                  <span className="feed-dot" />
                  <span className="feed-text">{describe(e, names)}</span>
                  <time className="mono">{timeOf(e.ts)}</time>
                </li>
              ))}
            </ol>
          </section>
        ))
      )}
    </div>
  );
}
