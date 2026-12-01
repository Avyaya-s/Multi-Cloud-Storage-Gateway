import { useEffect, useState } from "react";
import { api, type Provider } from "../api";
import { Logo } from "../components/Bits";
import { displayName, regionLabel } from "../ui";

const STEPS = [
  { n: "01", title: "Encrypt", body: "Every 4 MB piece is sealed with AES-256-GCM using a key made just for that file. Nothing readable ever leaves the gateway." },
  { n: "02", title: "Stripe", body: "Reed–Solomon coding turns each sealed piece into 6 shards. Any 4 rebuild it, at only 1.5× the storage." },
  { n: "03", title: "Spread", body: "No cloud gets more than 2 shards of a piece. Sensitive files keep at least 4 in India." },
  { n: "04", title: "Heal", body: "A background scrubber finds missing or damaged shards and rebuilds them, without ever needing a key." },
];

const STATS = [
  { value: "1.5×", label: "storage overhead, instead of 3× for full copies" },
  { value: "Any 1", label: "cloud can disappear with no data lost" },
  { value: "0", label: "readable bytes held by any cloud" },
  { value: "≥ 4/6", label: "shards kept in India for sensitive files" },
];

/** "Local (India)", "Azure (India)", "Cloudflare R2 (abroad)". */
function cloudLabel(p: Provider): string {
  const friendly = displayName(p.name);
  return friendly !== p.name ? `${friendly} (${p.jurisdiction === "IN" ? "India" : "abroad"})` : regionLabel(p);
}

export function Landing() {
  const [providers, setProviders] = useState<Provider[] | null>(null);
  useEffect(() => {
    api.providers().then(setProviders).catch(() => setProviders([]));
  }, []);
  const up = providers?.filter((p) => p.up).length ?? 0;

  return (
    <div className="landing">
      <nav className="land-nav">
        <Logo />
        <div className="land-nav-links">
          <a href="#how" onClick={(e) => { e.preventDefault(); document.getElementById("how")?.scrollIntoView({ behavior: "smooth" }); }}>How it works</a>
          <a href="/docs" target="_blank" rel="noreferrer">API</a>
          <a className="btn primary sm" href="#/app">Open dashboard</a>
        </div>
      </nav>

      <header className="hero">
        <div className="hero-copy">
          <p className="eyebrow">Multi-cloud striped storage gateway</p>
          <h1 className="display">Your files, striped across clouds.<br /><em>Readable by none of them.</em></h1>
          <p className="hero-sub">
            SovereignStripe encrypts every file, splits it into shards with built-in redundancy, and spreads
            them across independent clouds in India and abroad. Lose a whole cloud, and nothing is lost.
            Breach one, and there is nothing to read.
          </p>
          <div className="hero-cta">
            <a className="btn primary lg" href="#/app">Open dashboard</a>
            <a className="btn lg" href="#/app/files">Store a file</a>
          </div>
          <p className="live">
            <span className={`badge-dot ${providers === null ? "" : up === providers.length && up > 0 ? "ok" : "bad"}`} />
            {providers === null ? "Checking the gateway…" : providers.length === 0 ? "Gateway not reachable right now"
              : `Live: ${up} of ${providers.length} clouds online: ${providers.map(cloudLabel).join(", ")}`}
          </p>
        </div>
        <HeroVisual />
      </header>

      <section className="stats">
        {STATS.map((s) => (
          <div key={s.value} className="stat">
            <span className="stat-value display">{s.value}</span>
            <span className="stat-label">{s.label}</span>
          </div>
        ))}
      </section>

      <section id="how" className="how">
        <h2 className="display section-display">How it works</h2>
        <div className="steps">
          {STEPS.map((s) => (
            <article key={s.n} className="step">
              <span className="step-n mono">{s.n}</span>
              <h3>{s.title}</h3>
              <p>{s.body}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="closing">
        <h2 className="display section-display">See where every shard lives.</h2>
        <a className="btn primary lg" href="#/app">Open dashboard</a>
      </section>

      <footer className="land-foot">
        <Logo size={16} />
        <span>RV College of Engineering · Cloud Computing (IS355TBD) Experiential Learning</span>
      </footer>
    </div>
  );
}

/** A file is sealed, cut into 6 stripes, and 2 stripes land in each of 3 clouds. Pure CSS animation. */
function HeroVisual() {
  const clouds = [
    { name: "Local", tag: "India", cls: "in1" },
    { name: "Azure", tag: "India", cls: "in2" },
    { name: "Cloudflare R2", tag: "Abroad", cls: "ab1" },
  ];
  return (
    <div className="hero-visual" aria-hidden>
      <div className="hv-file">
        <span className="hv-file-label">results.pdf</span>
        <span className="hv-lock">AES-256-GCM</span>
      </div>
      <div className="hv-shards">
        {[0, 1, 2, 3, 4, 5].map((i) => (
          <span key={i} className={`hv-shard s${i} ${clouds[i % 3].cls} ${i >= 4 ? "parity" : ""}`} />
        ))}
      </div>
      <div className="hv-clouds">
        {clouds.map((c) => (
          <div key={c.name} className={`hv-cloud ${c.cls}`}>
            <div className="hv-slots"><span /><span /></div>
            <span className="hv-name">{c.name}</span>
            <span className="hv-tag">{c.tag}</span>
          </div>
        ))}
      </div>
    </div>
  );
}
