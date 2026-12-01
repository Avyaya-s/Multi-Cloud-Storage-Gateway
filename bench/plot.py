"""Figures for the paper and poster from bench/results/*.csv -> bench/figures/*.png (300 dpi).

    .venv\\Scripts\\python bench\\plot.py
"""

from __future__ import annotations

import csv
import statistics
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parent
RES, FIG = ROOT / "results", ROOT / "figures"
INK, SAFFRON, GREEN, SLATE, GREY = "#15161a", "#e2742a", "#24935a", "#4a6fb3", "#9a9ca3"

plt.rcParams.update({
    "font.family": "serif", "font.size": 8, "axes.titlesize": 8.5, "axes.labelsize": 8,
    "xtick.labelsize": 7.5, "ytick.labelsize": 7.5, "legend.fontsize": 7, "axes.spines.top": False,
    "axes.spines.right": False, "axes.grid": True, "grid.color": "#e6e6e6", "grid.linewidth": 0.6,
    "savefig.dpi": 300, "savefig.bbox": "tight", "figure.figsize": (3.4, 2.2),
})


def rows(name: str) -> list[dict]:
    with open(RES / name, encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def save(fig, name: str) -> None:  # type: ignore[no-untyped-def]
    FIG.mkdir(exist_ok=True)
    fig.savefig(FIG / name)
    plt.close(fig)
    print("wrote", FIG / name)


def fig_overhead() -> None:
    schemes = [("3x replication", 3.0, 2), ("RS(4,1)", 1.25, 1), ("RS(4,2)\n(ours)", 1.5, 2), ("RS(6,3)", 1.5, 3)]
    measured = [float(r["overhead"]) for r in rows("storage_overhead.csv")]
    fig, ax = plt.subplots()
    bars = ax.bar([s[0] for s in schemes], [s[1] for s in schemes],
                  color=[GREY, GREY, SAFFRON, GREY], width=0.6)
    for b, (_, _, tol) in zip(bars, schemes):
        ax.text(b.get_x() + b.get_width() / 2, b.get_height() + 0.05, f"tolerates {tol}", ha="center", fontsize=6.5)
    ax.axhline(statistics.mean(measured), color=INK, lw=0.8, ls="--")
    ax.text(-0.45, statistics.mean(measured) + 0.07, f"measured {statistics.mean(measured):.2f}x", ha="left", fontsize=6.5)
    ax.set_ylabel("Storage per byte of data (x)")
    ax.set_ylim(0, 3.5)
    ax.set_title("Storage overhead and failures tolerated")
    save(fig, "overhead.png")


def fig_size() -> None:
    data = defaultdict(list)
    for r in rows("size_vs_time.csv"):
        data[(r["config"], r["size_mb"], "up")].append(float(r["upload_s"]))
        data[(r["config"], r["size_mb"], "down")].append(float(r["download_s"]))
    sizes = sorted({int(k[1]) for k in data})
    fig, ax = plt.subplots()
    for cfg, op, color, ls, label in (("real", "up", SLATE, "-", "real clouds, upload"),
                                      ("real", "down", SLATE, "--", "real clouds, download"),
                                      ("local", "up", GREY, "-", "local only, upload"),
                                      ("local", "down", GREY, "--", "local only, download")):
        ys = [statistics.median(data[(cfg, str(s), op)]) for s in sizes]
        ax.plot(sizes, ys, marker="o", ms=3, color=color, ls=ls, lw=1.2, label=label)
    ax.set_xscale("log", base=2)
    ax.set_yscale("log")
    ax.set_xticks(sizes, [f"{s} MB" for s in sizes])
    ax.set_ylabel("Time (s, median)")
    ax.set_title("Upload/download time vs file size")
    ax.legend(frameon=False)
    save(fig, "size_vs_time.png")


def fig_availability() -> None:
    data = defaultdict(list)
    ok = defaultdict(list)
    for r in rows("availability.csv"):
        data[r["provider_down"]].append(float(r["download_s"]))
        ok[r["provider_down"]].append(r["ok"] == "True")
    order = ["none", "minio-in-1", "azure-india", "r2"]
    labels = ["none", "Local MinIO", "Azure India", "Cloudflare R2"]
    fig, ax = plt.subplots()
    bars = ax.bar(labels, [statistics.median(data[k]) for k in order],
                  color=[GREY, SAFFRON, GREEN, SLATE], width=0.6)
    for b, k in zip(bars, order):
        ax.text(b.get_x() + b.get_width() / 2, b.get_height(), "✓ correct" if all(ok[k]) else "✗ failed",
                ha="center", va="bottom", fontsize=6.5)
    ax.set_xlabel("Provider made unreachable")
    ax.set_ylabel("Download time (s, median)")
    ax.set_title("4 MB file still downloads with any one cloud down")
    save(fig, "availability.png")


def fig_segment() -> None:
    rs = rows("segment_size.csv")
    seg = [f"{r['segment_mb']} MB" for r in rs]
    fig, ax = plt.subplots()
    ax.bar(seg, [int(r["shard_requests_upload"]) for r in rs], color=SAFFRON, width=0.55)
    ax.set_ylabel("Shard uploads (requests)")
    ax.set_xlabel("Segment size (8 MB file)")
    ax2 = ax.twinx()
    ax2.plot(seg, [float(r["upload_s"]) for r in rs], color=INK, marker="o", ms=3, lw=1.2, label="upload time")
    ax2.set_ylabel("Upload time (s)")
    ax2.grid(False)
    ax2.spines["right"].set_visible(True)
    ax.set_title("Segment size: requests vs time")
    ax2.legend(frameon=False, loc="upper right")
    save(fig, "segment_size.png")


def fig_latency_aware() -> None:
    data = defaultdict(list)
    for r in rows("latency_aware.csv"):
        data[r["latency_aware"]].append(float(r["download_s"]))
    fig, ax = plt.subplots(figsize=(3.4, 1.8))
    ax.boxplot([data["false"], data["true"]], tick_labels=["off", "on"], widths=0.45,
               medianprops={"color": SAFFRON, "lw": 1.5})
    ax.set_xlabel("Latency-aware shard selection")
    ax.set_ylabel("4 MB download (s)")
    ax.set_title("Fetching from the fastest clouds first")
    save(fig, "latency_aware.png")


if __name__ == "__main__":
    fig_overhead()
    fig_size()
    fig_availability()
    fig_segment()
    fig_latency_aware()
