// Small presentation helpers shared by the components.
import type { FileStatus, Provider } from "./api";

// Colour encodes jurisdiction: warm tones for Indian providers, cool for abroad.
const INDIA = ["var(--in-1)", "var(--in-2)", "var(--in-3)"];
const ABROAD = ["var(--ab-1)", "var(--ab-2)", "var(--ab-3)"];

export function providerColor(name: string | null, providers: Provider[]): string {
  if (!name) return "var(--faint)";
  const p = providers.find((x) => x.name === name);
  const india = p ? p.jurisdiction === "IN" : false;
  const group = providers.filter((x) => (x.jurisdiction === "IN") === india).map((x) => x.name);
  const palette = india ? INDIA : ABROAD;
  return palette[Math.max(0, group.indexOf(name)) % palette.length];
}

// Friendly names for the UI. The provider id stays unchanged: shard rows in the database
// reference it, so renaming the id would orphan stored shards.
const DISPLAY: Record<string, string> = { r2: "Cloudflare R2" };

export function displayName(name: string | null): string {
  return name ? DISPLAY[name] ?? name : "—";
}

export function regionLabel(p: Provider): string {
  const host = p.endpoint.replace(/^https?:\/\//, "");
  const where = p.jurisdiction === "IN" ? "India" : "abroad";
  if (host.startsWith("127.0.0.1") || host.startsWith("localhost")) return `Local (${where})`;
  if (host.includes("blob.core.windows.net")) return `Azure (${where})`;
  if (host.includes("r2.cloudflarestorage.com")) return where === "abroad" ? "Outside India" : "India";
  if (host.includes("amazonaws.com")) return `AWS (${where})`;
  return p.jurisdiction === "IN" ? "India" : "Abroad";
}

export const POLICIES = [
  { value: "any", label: "Any cloud", hint: "Spread freely" },
  { value: "recoverable_in_india", label: "Recoverable in India", hint: "≥ 4 of 6 shards in India" },
  { value: "india_only", label: "India only", hint: "Every shard in India" },
] as const;

export function policyLabel(value: string): string {
  return POLICIES.find((p) => p.value === value)?.label ?? value;
}

export function statusTone(s: FileStatus): "ok" | "warn" | "bad" | "muted" {
  return s === "ACTIVE" ? "ok" : s === "DEGRADED" ? "warn" : s === "FAILED" ? "bad" : "muted";
}

export function ago(iso: string): string {
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return new Date(iso).toLocaleDateString();
}

export function ms(v: number | null | undefined): string {
  if (v == null) return "—";
  return v >= 1000 ? `${(v / 1000).toFixed(1)} s` : `${Math.round(v)} ms`;
}
