"""Poster figures -> docs/poster/figures/: methodology flowchart and a 2x2 results grid.

    .venv\\Scripts\\python docs\\poster\\make_poster_figures.py
"""

from __future__ import annotations

import csv
import statistics
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

HERE = Path(__file__).resolve().parent
OUT = HERE / "figures"
RES = HERE.parents[1] / "bench" / "results"
NAVY, INK, MUTED = "#002060", "#15161a", "#5b5e68"
SAFFRON, GREEN, SLATE, GREY, PALE = "#e2742a", "#24935a", "#4a6fb3", "#9a9ca3", "#eef2fa"
plt.rcParams.update({"font.family": "serif", "savefig.dpi": 220, "savefig.bbox": "tight"})


def box(ax, x, y, w, h, title, body="", ec=NAVY, fc="white", tsize=12.5, bsize=10.5):  # type: ignore[no-untyped-def]
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.12", fc=fc, ec=ec, lw=1.4))
    if body:
        ax.text(x + w / 2, y + h * 0.68, title, ha="center", va="center", fontsize=tsize, fontweight="bold", color=NAVY)
        ax.text(x + w / 2, y + h * 0.3, body, ha="center", va="center", fontsize=bsize, color=INK, linespacing=1.25)
    else:
        ax.text(x + w / 2, y + h / 2, title, ha="center", va="center", fontsize=tsize, fontweight="bold", color=NAVY)


def down(ax, x, y1, y2, color=NAVY, label=""):  # type: ignore[no-untyped-def]
    ax.add_patch(FancyArrowPatch((x, y1), (x, y2), arrowstyle="-|>", mutation_scale=14, color=color, lw=1.4))
    if label:
        ax.text(x + 0.12, (y1 + y2) / 2, label, fontsize=9.5, color=MUTED, va="center", style="italic")


def flowchart() -> None:
    fig, ax = plt.subplots(figsize=(7.4, 10.0))
    ax.set_xlim(0, 10)
    ax.set_ylim(-0.4, 12.4)
    ax.axis("off")
    x, w = 1.0, 8.0
    steps = [
        ("1. Upload", "file + residency policy via dashboard or REST API"),
        ("2. Segment", "streamed in 4 MiB pieces (16 MiB above 64 MiB)"),
        ("3. Encrypt (AES-256-GCM)", "per-file key, wrapped by an Argon2id master key;\nsegment index + last flag sealed in"),
        ("4. Erasure-code RS(4,2)", "6 shards per segment, any 4 rebuild it;\nSHA-256 fingerprint + random name each"),
        ("5. Write-ahead metadata", "shard map saved in PostgreSQL before upload"),
        ("6. Place", "at most 2 shards per cloud; India quota first\nfor 'recoverable in India' files"),
    ]
    y = 12.25
    for i, (t, b) in enumerate(steps):
        h = 1.25 if "\n" in b else 1.0
        box(ax, x, y - h, w, h, t, b)
        if i < len(steps) - 1:
            down(ax, 5.0, y - h, y - h - 0.38)
        y = y - h - 0.38
    # clouds
    cy = y - 1.25
    for i, (name, sub, c) in enumerate([("Local MinIO", "India", SAFFRON), ("Azure Blob", "India", GREEN),
                                        ("Cloudflare R2", "abroad", SLATE)]):
        cx = 0.4 + i * 3.15
        ax.add_patch(FancyBboxPatch((cx, cy), 2.9, 1.05, boxstyle="round,pad=0.02,rounding_size=0.12",
                                    fc="white", ec=c, lw=2))
        ax.add_patch(plt.Rectangle((cx + 0.3, cy + 0.68), 1.05, 0.22, color=c, lw=0))
        ax.add_patch(plt.Rectangle((cx + 1.5, cy + 0.68), 1.05, 0.22, color=c, lw=0))
        ax.text(cx + 1.45, cy + 0.38, name, ha="center", fontsize=10.5, fontweight="bold", color=INK)
        ax.text(cx + 1.45, cy + 0.12, f"{sub} · 2 of 6 shards", ha="center", fontsize=9.5, color=MUTED)
        ax.add_patch(FancyArrowPatch((5.0, y + 0.38 - 0.38), (cx + 1.45, cy + 1.05), arrowstyle="-|>",
                                     mutation_scale=12, color=MUTED, lw=1.1))
    # bottom: verdict + maintenance
    vy = cy - 1.95
    box(ax, 0.4, vy, 4.45, 1.65, "Verdict", "6/6 stored: ACTIVE\n5/6: DEGRADED (repair queued)\nfewer: rolled back", fc=PALE,
        tsize=11.5, bsize=9.5)
    box(ax, 5.15, vy, 4.45, 1.65, "Self-healing", "scrubber rebuilds lost or corrupt\nshards without any key;\ngarbage collector cleans up", fc=PALE,
        tsize=11.5, bsize=9.5)
    ax.text(5.0, vy - 0.45, "Download: fetch the 4 fastest shards -> verify SHA-256 -> decode -> decrypt",
            ha="center", fontsize=10, color=NAVY, style="italic")
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT / "flowchart.png", transparent=False, facecolor="white")
    plt.close(fig)


def _rows(name: str) -> list[dict]:
    with open(RES / name, encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def results_grid() -> None:
    """2x2 grid: overhead, availability, time vs size, segment size."""
    fig, axes = plt.subplots(2, 2, figsize=(7.6, 5.0))
    for ax in axes.flat:
        ax.spines[["top", "right"]].set_visible(False)
        ax.grid(True, color="#e6e6e6", lw=0.6)
        ax.tick_params(labelsize=8)

    ax = axes[0, 0]
    schemes = [("3x copies", 3.0), ("RS(4,1)", 1.25), ("RS(4,2)\nours", 1.5), ("RS(6,3)", 1.5)]
    ax.bar([s for s, _ in schemes], [v for _, v in schemes], color=[GREY, GREY, SAFFRON, GREY], width=0.6)
    measured = statistics.mean(float(r["overhead"]) for r in _rows("storage_overhead.csv"))
    ax.set_title(f"Storage overhead (measured {measured:.2f}x)", fontsize=9.5, color=NAVY)
    ax.set_ylabel("x data size", fontsize=8.5)

    ax = axes[0, 1]
    avail = defaultdict(list)
    for r in _rows("availability.csv"):
        avail[r["provider_down"]].append(float(r["download_s"]))
    order, labels = ["none", "minio-in-1", "azure-india", "r2"], ["none", "Local", "Azure", "R2"]
    ax.bar(labels, [statistics.median(avail[k]) for k in order], color=[GREY, SAFFRON, GREEN, SLATE], width=0.6)
    ax.set_title("4 MB download with one cloud down", fontsize=9.5, color=NAVY)
    ax.set_ylabel("seconds", fontsize=8.5)

    ax = axes[1, 0]
    t = defaultdict(list)
    for r in _rows("size_vs_time.csv"):
        t[(r["config"], int(r["size_mb"]))].append(float(r["upload_s"]))
    sizes = sorted({k[1] for k in t})
    for cfg, c, lab in (("real", SLATE, "real clouds"), ("local", GREY, "local only")):
        ax.plot(sizes, [statistics.median(t[(cfg, s)]) for s in sizes], marker="o", color=c, label=lab, lw=1.6)
    ax.set_xscale("log", base=2)
    ax.set_yscale("log")
    ax.set_xticks(sizes, [f"{s} MB" for s in sizes])
    ax.set_title("Upload time vs file size", fontsize=9.5, color=NAVY)
    ax.set_ylabel("seconds", fontsize=8.5)
    ax.legend(fontsize=7.5, frameon=False)

    ax = axes[1, 1]
    seg = _rows("segment_size.csv")
    ax.bar([f"{r['segment_mb']} MiB" for r in seg], [int(r["shard_requests_upload"]) for r in seg], color=SAFFRON, width=0.55)
    ax.set_title("Requests for an 8 MB file by segment size", fontsize=9.5, color=NAVY)
    ax.set_ylabel("shard uploads", fontsize=8.5)

    fig.tight_layout(h_pad=1.6, w_pad=1.6)
    fig.savefig(OUT / "results.png", facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    flowchart()
    if (RES / "segment_size.csv").exists():
        results_grid()
    print("poster figures in", OUT)
