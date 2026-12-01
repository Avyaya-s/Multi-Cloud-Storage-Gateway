"""Fill the RVCE EL poster template -> docs/poster/SovereignStripe-Poster.pptx.

Needs python-pptx (not a gateway dependency):  python docs/poster/build_poster.py
Numbers come from bench/results/*.csv, figures from docs/poster/figures/ (make_poster_figures.py).
"""

from __future__ import annotations

import csv
import statistics
import sys
from collections import defaultdict
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Inches, Pt

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TEMPLATE = ROOT / "5. Format for EL poster - V Semester.pptx"
OUT = HERE / "SovereignStripe-Poster.pptx"
RES = ROOT / "bench" / "results"
FONT, INK, NAVY = "Bookman Old Style", RGBColor(0x1A, 0x1A, 0x1A), RGBColor(0x00, 0x20, 0x60)


def rows(name: str) -> list[dict]:
    with open(RES / name, encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def med(xs: list[float]) -> float:
    return statistics.median(xs)


def numbers() -> dict[str, str]:
    size = rows("size_vs_time.csv")
    up = defaultdict(list)
    down = defaultdict(list)
    for r in size:
        up[(r["config"], r["size_mb"])].append(float(r["upload_s"]))
        down[(r["config"], r["size_mb"])].append(float(r["download_s"]))
    avail = defaultdict(list)
    for r in rows("availability.csv"):
        avail[r["provider_down"]].append(r["ok"] == "True")
    repair = [r for r in rows("repair_tamper.csv") if r["test"] == "repair_after_cloud_wipe"]
    lat = defaultdict(list)
    for r in rows("latency_aware.csv"):
        lat[r["latency_aware"]].append(float(r["download_s"]))
    seg = {r["segment_mb"]: r for r in rows("segment_size.csv")}
    return {
        "overhead": f"{statistics.mean(float(r['overhead']) for r in rows('storage_overhead.csv')):.2f}",
        "real_up4": f"{med(up[('real', '4')]):.1f}", "real_down4": f"{med(down[('real', '4')]):.1f}",
        "local_up4": f"{med(up[('local', '4')]):.1f}",
        "all_avail": "yes" if all(all(v) for v in avail.values()) else "no",
        "repair_shards": repair[0]["shards_lost"], "repair_s": f"{med([float(r['seconds']) for r in repair]):.1f}",
        "lat_off": f"{med(lat['false']):.2f}", "lat_on": f"{med(lat['true']):.2f}",
        "seg1": seg["1"]["shard_requests_upload"], "seg16": seg["16"]["shard_requests_upload"],
    }


def text_box(slide, x, y, w, h, paras, size=15, gap=4):  # type: ignore[no-untyped-def]
    """paras: list of strings; '• ' prefix = bullet; '**Head:** rest' = bold lead-in."""
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    for side in ("margin_left", "margin_right", "margin_top", "margin_bottom"):
        setattr(tf, side, Inches(0.05))
    for i, text in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(gap)
        lead, rest = "", text
        if text.startswith("**") and ":**" in text:
            lead, rest = text[2:].split(":**", 1)
            lead += ":"
        for t, bold in ((lead, True), (rest, False)):
            if not t:
                continue
            r = p.add_run()
            r.text = t
            f = r.font
            f.name, f.size, f.bold = FONT, Pt(size), bold
            f.color.rgb = NAVY if bold else INK
    return tb


def stat_strip(slide, x, y, w, items):  # type: ignore[no-untyped-def]
    """Row of big-number tiles."""
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import PP_ALIGN

    gap = 0.12
    tw = (w - gap * (len(items) - 1)) / len(items)
    for i, (big, small) in enumerate(items):
        sh = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x + i * (tw + gap)), Inches(y),
                                    Inches(tw), Inches(1.15))
        sh.fill.solid()
        sh.fill.fore_color.rgb = RGBColor(0xEE, 0xF2, 0xFA)
        sh.line.color.rgb = NAVY
        sh.line.width = Pt(1)
        tf = sh.text_frame
        tf.word_wrap = True
        for j, (t, size, bold) in enumerate(((big, 24, True), (small, 10.5, False))):
            p = tf.paragraphs[0] if j == 0 else tf.add_paragraph()
            p.alignment = PP_ALIGN.CENTER
            r = p.add_run()
            r.text = t
            r.font.name, r.font.size, r.font.bold = FONT, Pt(size), bold
            r.font.color.rgb = NAVY if bold else INK


def clear_placeholders(slide) -> None:  # type: ignore[no-untyped-def]
    """Remove the template's bracketed instruction texts (some live inside a group)."""
    def walk(shapes):  # type: ignore[no-untyped-def]
        for sh in list(shapes):
            if sh.shape_type == 6:  # group
                walk(sh.shapes)
            elif sh.has_text_frame and sh.text_frame.text.strip().startswith("["):
                sh._element.getparent().remove(sh._element)
            elif sh.name == "Google Shape;149;p1" and sh.has_text_frame and not sh.text_frame.text.strip():
                sh._element.getparent().remove(sh._element)
    walk(slide.shapes)


def set_header(slide) -> None:  # type: ignore[no-untyped-def]
    for sh in slide.shapes:
        if not sh.has_text_frame:
            continue
        t = sh.text_frame.text
        if t.startswith("Title:"):
            p = sh.text_frame.paragraphs[0]
            p.runs[0].text = "Title: "
            r = p.add_run()
            r.text = "SovereignStripe – Multi-Cloud Striped Storage Gateway"
            r.font.size, r.font.bold, r.font.name = Pt(24), True, "Trebuchet MS"
            r.font.color.rgb = NAVY
            for extra in p.runs[1:-1]:
                extra.text = ""
        elif t.startswith("Student Name"):
            lines = ["Avyaya S Yekkar | Varad Bidada | Ankitha R | Akshatha K",
                     "1RV24CS057 | 1RV24CS062 | 1RV25CS405 | 1RV25CS404   ·   Guide: Dr. Nagaraja G S"]
            for p, line in zip(sh.text_frame.paragraphs, lines):
                if p.runs:
                    p.runs[0].text = line
                    for extra in p.runs[1:]:
                        extra.text = ""
        elif t.strip() == "SDG:":
            sh.text_frame.paragraphs[0].runs[0].text = "SDG: 9"


def main() -> None:
    n = numbers()
    prs = Presentation(str(TEMPLATE))
    s = prs.slides[0]
    clear_placeholders(s)
    set_header(s)
    L, LW, R, RW = 0.42, 7.7, 8.62, 7.62

    text_box(s, L, 2.82, LW, 2.9, [
        "Most organisations keep their files with a single cloud provider. One outage makes every file "
        "unreachable, leaving the provider is slow and costly, and the provider (or anyone who breaches it) "
        "can read the data. SovereignStripe is a gateway that encrypts every file, splits it into shards "
        "with built-in redundancy, and spreads them across independent clouds in India and abroad.",
    ])
    stat_strip(s, L + 0.1, 4.45, LW - 0.2, [
        ("1.5×", "storage, vs 3× copies"), ("Any 1", "cloud can fail"), ("0", "readable bytes in a cloud"),
        ("3", "real clouds: India + abroad")])
    text_box(s, L, 6.27, LW, 2.85, [
        "**Availability:** when the single provider has an outage, every file is unreachable until it recovers.",
        "**Lock-in:** moving terabytes to another provider is slow and costly, so price or policy changes must be accepted.",
        "**Confidentiality:** files stored in the clear can be read by the provider, its staff, or anyone who breaches the account.",
        "**Cost of the usual fix:** keeping 3 full copies survives outages, but triples storage and lets 3 providers read the data.",
        "**Residency:** India's DPDP Act, 2023 makes where personal data lives a compliance question.",
        "Need: a system that survives losing any one cloud, lets no cloud read the data, keeps sensitive "
        "files recoverable in India, and costs far less than full replication.",
    ], size=13, gap=3)
    text_box(s, L, 9.68, LW, 2.2, [
        "• Client-side envelope encryption (AES-256-GCM, Argon2id master key).",
        "• RS(4,2) erasure coding, at most 2 of 6 shards per cloud.",
        "• Self-healing: rebuild lost or corrupt shards automatically.",
        "• India-residency placement: sensitive files stay recoverable within India.",
        "• Run on real public clouds and measure cost, speed and recovery against replication.",
    ], size=14, gap=2)
    s.shapes.add_picture(str(HERE / "figures" / "flowchart.png"), Inches(L + 0.1), Inches(12.45), width=Inches(7.45))

    text_box(s, R, 2.82, RW, 4.4, [
        "**Backend:** Python 3.13, FastAPI, asyncio, APScheduler",
        "**Security:** cryptography (AES-256-GCM, HKDF), argon2-cffi (Argon2id)",
        "**Erasure coding:** zfec (Reed–Solomon RS(4,2))",
        "**Cloud storage:** MinIO (local), Microsoft Azure Blob Storage (India South Central), "
        "Cloudflare R2; aioboto3 and Azure SDK adapters",
        "**Metadata:** PostgreSQL, SQLAlchemy (async)",
        "**Dashboard:** React, TypeScript, Vite, Recharts",
        "**DevOps & testing:** Docker Compose, Git/GitHub, pytest, Hypothesis",
    ], size=14, gap=3)
    for i, img in enumerate(("ss-landing-crop.png", "ss-dashboard.png")):
        pic = s.shapes.add_picture(str(HERE / "figures" / img), Inches(R + 0.15 + i * 3.75), Inches(5.42),
                                   width=Inches(3.6))
        pic.line.color.rgb, pic.line.width = RGBColor(0xC8, 0xC9, 0xC4), Pt(0.75)
    text_box(s, R, 7.0, RW, 0.3, ["Web dashboard: landing page (left) and live overview of files and clouds (right)."],
             size=10)
    s.shapes.add_picture(str(HERE / "figures" / "results.png"), Inches(R + 0.25), Inches(7.78), width=Inches(7.1))
    text_box(s, R, 12.28, RW, 0.55, [
        f"Measured storage {n['overhead']}× vs 3× for copies · 4 MB upload {n['real_up4']} s on real clouds "
        f"({n['local_up4']} s local) · every download correct with any one cloud down.",
    ], size=11.5)
    text_box(s, R, 13.3, RW, 3.45, [
        f"• Any single cloud can fail with no data lost; files still downloaded correctly with each cloud cut off.",
        f"• No cloud holds readable data: shards are encrypted with random names; file names are encrypted too.",
        f"• A wiped cloud's {n['repair_shards']} shards were rebuilt in {n['repair_s']} s without any key; "
        "tampered shards are always detected.",
        "• 'Recoverable in India' files keep ≥ 4 of 6 shards in India and were rebuilt with the foreign cloud blocked.",
        "• Real clouds exposed real problems: least-privilege permissions, region limits, slow uplinks.",
    ], size=13.5, gap=3)
    text_box(s, R, 17.32, RW, 2.6, [
        "**Product:** working gateway running on Azure India + Cloudflare R2 + local storage, with a web "
        "dashboard, 122 automated tests and a documented problems log.",
        "**Publication:** IEEE-format research paper drafted for conference submission.",
        "**Reproducible evaluation:** one-command benchmark suite on real clouds, results as CSV + graphs.",
        "**Engineering record:** 23 real-world problems documented with cause, fix and lesson.",
        "**Extensible design:** any S3-compatible or Azure store plugs in through one adapter interface.",
    ], size=13.5, gap=4)
    text_box(s, R, 20.5, RW, 2.55, [
        "[1] I. S. Reed, G. Solomon, “Polynomial codes over certain finite fields,” J. SIAM, 1960.",
        "[2] H. Abu-Libdeh et al., “RACS: A case for cloud storage diversity,” ACM SoCC, 2010.",
        "[3] A. Bessani et al., “DepSky: Dependable and secure storage in a cloud-of-clouds,” EuroSys, 2011.",
        "[4] M. Dworkin, NIST SP 800-38D (GCM), 2007; RFC 9106 (Argon2), 2021.",
        "[5] MeitY, Digital Personal Data Protection Act, 2023.",
    ], size=10.5, gap=1)
    prs.save(str(OUT))
    print("saved", OUT)


if __name__ == "__main__":
    sys.exit(main())
