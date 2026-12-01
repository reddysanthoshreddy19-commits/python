"""Matplotlib charts. Each function returns a Figure (Streamlit shows it,
the CLI saves it as PNG). Uses the non-GUI 'Agg' backend so it works anywhere."""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402

GREEN = "#2E7D32"
PALETTE = ["#2E7D32", "#F9A825", "#6D4C41", "#C62828", "#1565C0", "#8E24AA"]
STATUS_COLORS = {"Planned": "#90A4AE", "Sown": "#F9A825", "Growing": "#66BB6A",
                 "Harvested": "#2E7D32", "Failed": "#C62828"}


def _style(ax, title, xlabel="", ylabel=""):
    ax.set_title(title, fontsize=12, fontweight="bold", loc="left")
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", alpha=0.3)


def _empty(fig, ax, title):
    _style(ax, title)
    ax.text(0.5, 0.5, "No data yet", ha="center", va="center", transform=ax.transAxes, color="grey")
    ax.set_xticks([])
    ax.set_yticks([])
    return fig


def status_chart(summary: dict) -> Figure:
    fig, ax = plt.subplots(figsize=(6, 3.5))
    data = {k: v for k, v in summary["by_status"].items() if v}
    if not data:
        return _empty(fig, ax, "Plantings by status")
    bars = ax.bar(data.keys(), data.values(), color=[STATUS_COLORS[k] for k in data])
    ax.bar_label(bars)
    _style(ax, "Plantings by status", ylabel="Plantings")
    fig.tight_layout()
    return fig


def category_yield_chart(summary: dict) -> Figure:
    fig, ax = plt.subplots(figsize=(6, 3.5))
    cats = summary["by_category"]
    if not cats:
        return _empty(fig, ax, "Yield by category")
    names = list(cats)
    yields = [cats[c]["yield_kg"] for c in names]
    bars = ax.barh(names, yields, color=PALETTE[: len(names)])
    ax.bar_label(bars, fmt="%.1f kg", padding=3)
    _style(ax, "Harvest yield by category", xlabel="kg")
    ax.grid(axis="x", alpha=0.3)
    ax.grid(axis="y", visible=False)
    fig.tight_layout()
    return fig


def bed_yield_chart(summary: dict) -> Figure:
    fig, ax = plt.subplots(figsize=(6, 3.5))
    usage = summary["bed_usage"]
    if not usage:
        return _empty(fig, ax, "Yield per bed")
    labels = [u.bed.bed_id for u in usage]
    values = [u.yield_per_sqm for u in usage]
    colors = ["#C62828" if u.overcrowded else GREEN for u in usage]
    ax.bar(labels, values, color=colors)
    _style(ax, "Yield per m² by bed (red = overcrowded)", ylabel="kg / m²")
    fig.tight_layout()
    return fig


def monthly_trend_chart(summary: dict) -> Figure:
    fig, ax = plt.subplots(figsize=(8, 3.5))
    sow = summary["sowings_by_month"]
    yld = summary["yield_by_month"]
    months = sorted(set(sow) | set(yld))
    if not months:
        return _empty(fig, ax, "Monthly trend")
    ax.bar(months, [sow.get(m, 0) for m in months], color="#A5D6A7", label="Sowings")
    ax.set_ylabel("Sowings")
    ax2 = ax.twinx()
    ax2.plot(months, [yld.get(m, 0) for m in months], color=GREEN, marker="o", linewidth=2,
             label="Yield (kg)")
    ax2.set_ylabel("Yield (kg)")
    ax2.spines[["top"]].set_visible(False)
    _style(ax, "Monthly trend: sowings vs harvest yield")
    ax.tick_params(axis="x", rotation=45)
    handles = ax.get_legend_handles_labels()[0] + ax2.get_legend_handles_labels()[0]
    ax.legend(handles, ["Sowings", "Yield (kg)"], loc="upper left", frameon=False)
    fig.tight_layout()
    return fig


ALL_CHARTS = {
    "status": status_chart,
    "category_yield": category_yield_chart,
    "bed_yield": bed_yield_chart,
    "monthly_trend": monthly_trend_chart,
}
