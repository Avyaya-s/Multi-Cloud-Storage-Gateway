import { useState } from "react";
import type { FileInfo } from "../api";
import { useGatewayData } from "../data";
import { go } from "../router";
import { Logo, useToast } from "../components/Bits";
import { FileDrawer } from "../components/FileDrawer";
import { UploadDialog } from "../components/UploadDialog";
import { ActivityView } from "../views/ActivityView";
import { CloudsView } from "../views/CloudsView";
import { FilesView } from "../views/FilesView";
import { Overview } from "../views/Overview";

const NAV = [
  { route: "/app", label: "Overview" },
  { route: "/app/files", label: "Files" },
  { route: "/app/clouds", label: "Clouds" },
  { route: "/app/activity", label: "Activity" },
];

export function Dashboard({ route }: { route: string }) {
  const data = useGatewayData();
  const toast = useToast();
  const [uploading, setUploading] = useState(false);
  const [openId, setOpenId] = useState<string | null>(null);
  const openFile = data.files.find((f) => f.id === openId) ?? null;
  const up = data.providers.filter((p) => p.up).length;

  const onOpen = (f: FileInfo) => setOpenId(f.id);
  const onUploaded = (f: FileInfo) => {
    data.names.set(f.id, f.name);
    toast(`Stored ${f.name}${f.status === "DEGRADED" ? " (one shard pending repair)" : ""}`, "ok");
    data.refresh();
    setOpenId(f.id);
  };

  const view = (() => {
    switch (route) {
      case "/app/files": return <FilesView data={data} onOpen={onOpen} onUpload={() => setUploading(true)} />;
      case "/app/clouds": return <CloudsView data={data} />;
      case "/app/activity": return <ActivityView data={data} />;
      default: return <Overview data={data} onOpen={onOpen} onUpload={() => setUploading(true)} />;
    }
  })();

  return (
    <div className="app">
      <aside className="sidebar">
        <a href="#/" className="side-logo" aria-label="SovereignStripe home"><Logo /></a>
        <nav className="side-nav" aria-label="Dashboard">
          {NAV.map((n) => (
            <a key={n.route} href={`#${n.route}`} className={route === n.route ? "is-active" : ""}
              aria-current={route === n.route ? "page" : undefined}>{n.label}</a>
          ))}
        </nav>
        <div className="side-foot">
          <div className={`side-status ${data.online === false ? "bad" : up === data.providers.length ? "ok" : "warn"}`}>
            <span className="badge-dot" />
            {data.online === null ? "Connecting…" : data.online === false ? "Gateway offline"
              : `${up} of ${data.providers.length} clouds online`}
          </div>
          <a className="side-link" href="/docs" target="_blank" rel="noreferrer">API docs ↗</a>
        </div>
      </aside>

      <div className="main">
        <div className="mobile-bar">
          <a href="#/"><Logo size={18} /></a>
          <select value={route} onChange={(e) => go(e.target.value)} aria-label="Section">
            {NAV.map((n) => <option key={n.route} value={n.route}>{n.label}</option>)}
          </select>
        </div>
        {data.online === false && (
          <p className="banner">Can't reach the gateway. Start it with <code>uvicorn gateway.api.routes:app</code>.</p>
        )}
        {view}
      </div>

      <UploadDialog open={uploading} onClose={() => setUploading(false)} onUploaded={onUploaded} />
      <FileDrawer file={openFile} providers={data.providers} onClose={() => setOpenId(null)}
        onDeleted={() => { setOpenId(null); data.refresh(); }} />
    </div>
  );
}
