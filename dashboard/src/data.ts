import { useCallback, useRef, useState } from "react";
import { api, type FileInfo, type GatewayEvent, type Provider } from "./api";
import { usePoll } from "./hooks";

export interface LatencySample {
  t: number;
  ms: number | null;
}

export interface GatewayData {
  online: boolean | null;
  files: FileInfo[];
  events: GatewayEvent[];
  providers: Provider[];
  history: Record<string, LatencySample[]>;
  names: Map<string, string>; // remembers names of deleted files for the activity feed
  refresh: () => Promise<void>;
}

const FAST_MS = 2500;
const PROVIDERS_MS = 4000; // a down cloud takes ~2 s to time out, so poll it less often
const HISTORY = 40;

export function useGatewayData(withEvents = true): GatewayData {
  const [online, setOnline] = useState<boolean | null>(null);
  const [files, setFiles] = useState<FileInfo[]>([]);
  const [events, setEvents] = useState<GatewayEvent[]>([]);
  const [providers, setProviders] = useState<Provider[]>([]);
  const [history, setHistory] = useState<Record<string, LatencySample[]>>({});
  const names = useRef(new Map<string, string>());

  const refresh = useCallback(async () => {
    try {
      const [f, e] = await Promise.all([api.files(), withEvents ? api.events(80) : Promise.resolve([])]);
      f.forEach((x) => names.current.set(x.id, x.name));
      setFiles(f);
      setEvents(e);
      setOnline(true);
    } catch {
      setOnline(false);
    }
  }, [withEvents]);

  const refreshProviders = useCallback(async () => {
    try {
      const p = await api.providers();
      const t = Date.now();
      setProviders(p);
      setHistory((h) => {
        const next: Record<string, LatencySample[]> = {};
        for (const x of p) next[x.name] = [...(h[x.name] ?? []), { t, ms: x.latency_ms }].slice(-HISTORY);
        return next;
      });
    } catch {
      /* `online` is tracked by the fast loop */
    }
  }, []);

  usePoll(refresh, FAST_MS);
  usePoll(refreshProviders, PROVIDERS_MS);
  return { online, files, events, providers, history, names: names.current, refresh };
}
