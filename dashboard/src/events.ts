import type { GatewayEvent } from "./api";
import { displayName } from "./ui";

export type Tone = "ok" | "warn" | "bad" | "muted";

const TONE: Record<string, Tone> = {
  UPLOAD: "ok", REPAIR: "ok", FILE_HEALED: "ok",
  REROUTE: "warn", REPAIR_QUEUED: "warn", STALE_UPLOAD: "warn",
  ROLLBACK: "bad", CORRUPT: "bad", REPAIR_FAILED: "bad",
};

export const toneOf = (e: GatewayEvent): Tone => TONE[e.type] ?? "muted";

export const isMaintenance = (e: GatewayEvent) => e.type === "SCRUB" || e.type === "GC";

/** Routine scrub/cleanup runs that found nothing: hidden by default. */
export function isNoise(e: GatewayEvent): boolean {
  const d = e.details;
  if (e.type === "SCRUB") return !Number(d.repaired) && !Number(d.missing_found) && !Number(d.corrupt_found);
  if (e.type === "GC") return !Number(d.objects_deleted) && !Number(d.orphans_deleted);
  return false;
}

export function describe(e: GatewayEvent, names: Map<string, string>): string {
  const d = e.details;
  // Names are stored encrypted and events hold only ids; files deleted before this page
  // loaded are therefore anonymous here.
  const name = (id: unknown) => names.get(String(id ?? "")) ?? "A file";
  switch (e.type) {
    case "UPLOAD": return `${name(d.file_id)} stored (${String(d.status).toLowerCase()})`;
    case "REROUTE": return `${name(d.file_id)}: shard ${d.shard_index} moved ${displayName(String(d.from))} → ${displayName(String(d.to))}`;
    case "REPAIR_QUEUED": return `${name(d.file_id)} is missing a shard; repair queued`;
    case "ROLLBACK": return `An upload was rolled back (${d.reason})`;
    case "CORRUPT": return `${name(d.file_id)}: a damaged shard was detected and bypassed`;
    case "DELETE": return `${name(d.file_id)} deleted`;
    case "REPAIR": return `${name(d.file_id)}: shard ${d.shard_index} rebuilt on ${displayName(String(d.provider))}`;
    case "REPAIR_FAILED": return `${name(d.file_id)}: segment ${d.seg_index} could not be repaired yet`;
    case "FILE_HEALED": return `${name(d.file_id)} is back to 6/6 shards`;
    case "STALE_UPLOAD": return `An unfinished upload was cleaned up`;
    case "SCRUB":
      return `${d.deep ? "Deep" : "Quick"} scrub checked ${d.shards_checked} shards, repaired ${d.repaired}` +
        (Number(d.unreachable) ? `, ${d.unreachable} unreachable` : "");
    case "GC": return `Cleanup removed ${Number(d.objects_deleted) + Number(d.orphans_deleted)} leftover objects`;
    default: return e.type.toLowerCase();
  }
}

export function timeOf(iso: string): string {
  return new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}
