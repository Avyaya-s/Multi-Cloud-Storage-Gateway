"""Architecture and pipeline diagrams for the paper/poster -> docs/paper/figures/*.png.

    .venv\\Scripts\\python docs\\paper\\make_diagrams.py
"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

OUT = Path(__file__).resolve().parent / "figures"
INK, MUTED, LINE = "#15161a", "#6b6e78", "#c8c9c4"
SAFFRON, GREEN, SLATE = "#e2742a", "#24935a", "#4a6fb3"
plt.rcParams.update({"font.family": "serif", "font.size": 7, "savefig.dpi": 300, "savefig.bbox": "tight"})


def box(ax, x, y, w, h, text, fc="white", ec=INK, size=6.2, bold_first=False):  # type: ignore[no-untyped-def]
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.06", fc=fc, ec=ec, lw=0.8))
    if bold_first and "\n" in text:
        head, rest = text.split("\n", 1)
        ax.text(x + w / 2, y + h * 0.72, head, ha="center", va="center", fontsize=size, fontweight="bold")
        ax.text(x + w / 2, y + h * 0.34, rest, ha="center", va="center", fontsize=size - 0.4, color=INK, linespacing=1.2)
    else:
        ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=size, linespacing=1.2)


def arrow(ax, x1, y1, x2, y2, color=INK):  # type: ignore[no-untyped-def]
    ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="-|>", mutation_scale=7, color=color, lw=0.8))


def architecture() -> None:
    fig, ax = plt.subplots(figsize=(7.0, 3.2))
    ax.set_xlim(0, 10.4)
    ax.set_ylim(0.1, 4.7)
    ax.axis("off")
    box(ax, 0.05, 3.3, 1.55, 0.75, "Client\nweb dashboard\nor REST API", size=6.4)
    ax.add_patch(FancyBboxPatch((2.0, 0.55), 5.6, 4.0, boxstyle="round,pad=0.02,rounding_size=0.1",
                                fc="#fafaf7", ec=LINE, lw=0.8))
    ax.text(2.15, 4.35, "SovereignStripe gateway (Python, FastAPI, asyncio)", fontsize=7, fontweight="bold", va="center")
    steps = ["Segment\n4 / 16 MiB", "Encrypt\nAES-256-GCM", "Erasure-code\nRS(4,2)", "Place\n2 per cloud"]
    for i, s in enumerate(steps):
        x = 2.15 + i * 1.36
        box(ax, x, 3.3, 1.2, 0.75, s, size=5.7)
        if i:
            arrow(ax, x - 0.16, 3.67, x, 3.67)
    arrow(ax, 1.6, 3.67, 2.15, 3.67)
    lower = [("Key management\nArgon2id KEK wraps each\nfile's DEK; HKDF sub-keys", 2.15, 2.2),
             ("Residency policy\nany / recoverable in India\n/ India only", 4.95, 2.2),
             ("Workers\nscrubber (self-repair),\ngarbage collector", 2.15, 1.05),
             ("Metadata (PostgreSQL)\nwrite-ahead shard map,\nwrapped keys, enc. names", 4.95, 1.05)]
    for text, x, y in lower:
        box(ax, x, y, 2.5, 0.85, text, bold_first=True)
    clouds = [("Local MinIO\nIndia, on-premise", SAFFRON), ("Azure Blob\nIndia South Central", GREEN),
              ("Cloudflare R2\noutside India", SLATE)]
    for i, (name, c) in enumerate(clouds):
        y = 3.3 - i * 1.25
        box(ax, 8.15, y, 2.15, 0.85, name + "\n2 of 6 shards", ec=c, bold_first=True)
        ax.add_patch(plt.Rectangle((8.15, y + 0.02), 0.07, 0.81, color=c, lw=0))
        arrow(ax, 7.6, 3.67 - 0.25 * i, 8.15, y + 0.42, color=MUTED)
    ax.text(9.22, 0.58, "S3 API / Azure Blob API", ha="center", fontsize=6, color=MUTED)
    ax.text(4.8, 0.28, "Clouds receive only random-named, encrypted shards; any 4 of 6 rebuild a segment.",
            ha="center", fontsize=6.3, color=MUTED, style="italic")
    OUT.mkdir(exist_ok=True)
    fig.savefig(OUT / "architecture.png")
    plt.close(fig)


def stripes() -> None:
    """One segment -> 6 shards -> 2 per cloud; for sensitive files the 4 data shards stay in India."""
    fig, ax = plt.subplots(figsize=(3.4, 1.5))
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 3.8)
    ax.axis("off")
    box(ax, 0.05, 2.55, 2.7, 0.8, "encrypted\n4 MiB segment", size=6)
    colors = [SAFFRON, GREEN, SAFFRON, GREEN, SLATE, SLATE]
    for i, c in enumerate(colors):
        x = 3.25 + i * 1.12
        if i < 4:
            ax.add_patch(plt.Rectangle((x, 2.7), 0.95, 0.5, color=c, lw=0))
        else:
            ax.add_patch(plt.Rectangle((x, 2.7), 0.95, 0.5, fc="white", ec=c, hatch="////", lw=0.8))
        ax.text(x + 0.47, 2.5, "data" if i < 4 else "parity", ha="center", va="top", fontsize=5.5, color=MUTED)
    arrow(ax, 2.8, 2.95, 3.2, 2.95)
    for i, (name, c) in enumerate([("Local (IN)", SAFFRON), ("Azure (IN)", GREEN), ("R2 (abroad)", SLATE)]):
        box(ax, 0.3 + i * 3.25, 0.2, 2.9, 0.75, f"{name}\n2 shards", ec=c, size=6)
    ax.text(5.0, 1.55, "any 4 of 6 rebuild a segment; >= 4 stay in India for sensitive files",
            ha="center", fontsize=5.8, color=MUTED, style="italic")
    fig.savefig(OUT / "stripes.png")
    plt.close(fig)


if __name__ == "__main__":
    architecture()
    stripes()
    print("figures written to", OUT)
