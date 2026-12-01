"""Executive summary: totals, averages, status indicators, trends + exports."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime

from .logic import bed_usage, find_warnings, health_flag, timing_label
from .models import ACTIVE_STATUSES, CATEGORIES, STATUSES, Bed, Planting
from .storage import records_to_csv


def compute_summary(beds: list[Bed], plantings: list[Planting], today: date | None = None) -> dict:
    today = today or date.today()
    harvested = [p for p in plantings if p.status == "Harvested"]
    failed = [p for p in plantings if p.status == "Failed"]
    active = [p for p in plantings if p.status in ACTIVE_STATUSES]
    finished = len(harvested) + len(failed)

    total_yield = sum(p.yield_kg for p in harvested)
    actual_days = [(p.harvest_date - p.sow_date).days for p in harvested if p.harvest_date]
    on_time = [p for p in harvested if p.harvest_date
               and (p.harvest_date - p.sow_date).days <= p.days_to_harvest + 7]
    total_area = sum(b.size_sqm for b in beds)

    by_status = Counter(p.status for p in plantings)
    by_flag = Counter(health_flag(p, today) for p in plantings)

    by_category = {}
    for cat in CATEGORIES:
        items = [p for p in plantings if p.category == cat]
        if not items:
            continue
        cat_harvested = [p for p in items if p.status == "Harvested"]
        by_category[cat] = {
            "plantings": len(items),
            "plants": sum(p.quantity for p in items),
            "harvested": len(cat_harvested),
            "yield_kg": round(sum(p.yield_kg for p in cat_harvested), 2),
        }

    crop_yield = defaultdict(float)
    for p in harvested:
        crop_yield[p.plant_name] += p.yield_kg
    top_crops = sorted(crop_yield.items(), key=lambda kv: kv[1], reverse=True)[:5]

    sowings_by_month = Counter(p.sow_date.strftime("%Y-%m") for p in plantings)
    yield_by_month = defaultdict(float)
    for p in harvested:
        if p.harvest_date:
            yield_by_month[p.harvest_date.strftime("%Y-%m")] += p.yield_kg

    usage = [bed_usage(b, plantings) for b in beds]
    warnings = find_warnings(beds, plantings, today)

    return {
        "generated_on": today.isoformat(),
        "total_beds": len(beds),
        "total_area_sqm": round(total_area, 1),
        "total_plantings": len(plantings),
        "total_plants": sum(p.quantity for p in plantings),
        "active_plantings": len(active),
        "harvested_plantings": len(harvested),
        "failed_plantings": len(failed),
        "planned_plantings": by_status.get("Planned", 0),
        "total_yield_kg": round(total_yield, 2),
        "avg_yield_per_harvest_kg": round(total_yield / len(harvested), 2) if harvested else 0.0,
        "yield_per_sqm": round(total_yield / total_area, 2) if total_area else 0.0,
        "avg_days_to_harvest_actual": round(sum(actual_days) / len(actual_days), 1) if actual_days else 0.0,
        "avg_days_to_harvest_expected": round(sum(p.days_to_harvest for p in plantings) / len(plantings), 1)
        if plantings else 0.0,
        "success_rate_pct": round(100 * len(harvested) / finished, 1) if finished else 0.0,
        "on_time_rate_pct": round(100 * len(on_time) / len(harvested), 1) if harvested else 0.0,
        "by_status": {s: by_status.get(s, 0) for s in STATUSES},
        "by_flag": dict(by_flag),
        "by_category": by_category,
        "top_crops": [(name, round(kg, 2)) for name, kg in top_crops],
        "sowings_by_month": dict(sorted(sowings_by_month.items())),
        "yield_by_month": {k: round(v, 2) for k, v in sorted(yield_by_month.items())},
        "bed_usage": usage,
        "warnings": warnings,
        "overdue_count": by_flag.get("OVERDUE", 0) + by_flag.get("CRITICAL", 0),
        "due_soon_count": by_flag.get("DUE", 0),
    }


# ---- Exports ------------------------------------------------------------

def summary_markdown(summary: dict, plantings: list[Planting], today: date | None = None) -> str:
    today = today or date.today()
    s = summary
    lines = [
        "# Community Garden Planner - Summary Report",
        f"_Generated on {s['generated_on']}_",
        "",
        "## Key metrics",
        "| Metric | Value |", "|---|---|",
        f"| Garden beds | {s['total_beds']} ({s['total_area_sqm']} m²) |",
        f"| Plantings (plants) | {s['total_plantings']} ({s['total_plants']}) |",
        f"| Active / Harvested / Failed / Planned | {s['active_plantings']} / {s['harvested_plantings']} / "
        f"{s['failed_plantings']} / {s['planned_plantings']} |",
        f"| Total yield | {s['total_yield_kg']} kg |",
        f"| Avg yield per harvest | {s['avg_yield_per_harvest_kg']} kg |",
        f"| Yield per m² | {s['yield_per_sqm']} kg |",
        f"| Avg days to harvest (actual vs expected) | {s['avg_days_to_harvest_actual']} vs "
        f"{s['avg_days_to_harvest_expected']} |",
        f"| Success rate | {s['success_rate_pct']}% |",
        f"| On-time harvests | {s['on_time_rate_pct']}% |",
        f"| Overdue / due soon | {s['overdue_count']} / {s['due_soon_count']} |",
        "",
        "## By category",
        "| Category | Plantings | Plants | Harvested | Yield (kg) |", "|---|---|---|---|---|",
    ]
    for cat, v in s["by_category"].items():
        lines.append(f"| {cat} | {v['plantings']} | {v['plants']} | {v['harvested']} | {v['yield_kg']} |")

    lines += ["", "## Bed usage",
              "| Bed | Name | Size m² | Active | Plants/m² | Yield kg |", "|---|---|---|---|---|---|"]
    for u in s["bed_usage"]:
        flag = " ⚠" if u.overcrowded else ""
        lines.append(f"| {u.bed.bed_id} | {u.bed.name} | {u.bed.size_sqm} | {u.active_plantings} | "
                     f"{u.density}{flag} | {u.total_yield_kg} |")

    lines += ["", "## Top crops by yield"]
    lines += [f"{i}. {name} - {kg} kg" for i, (name, kg) in enumerate(s["top_crops"], 1)] or ["_No harvests yet._"]

    lines += ["", "## Warnings"]
    if s["warnings"]:
        lines += [f"- **{w.level.upper()}** [{w.record_id}] {w.message}" for w in s["warnings"]]
    else:
        lines.append("_No warnings._")

    lines += ["", "## All plantings",
              "| ID | Plant | Bed | Category | Sown | Status | Timing | Yield kg |",
              "|---|---|---|---|---|---|---|---|"]
    for p in sorted(plantings, key=lambda x: x.sow_date):
        lines.append(f"| {p.planting_id} | {p.plant_name} | {p.bed_id} | {p.category} | {p.sow_date} | "
                     f"{p.status} | {timing_label(p, today)} | {p.yield_kg} |")
    return "\n".join(lines) + "\n"


def summary_text(summary: dict) -> str:
    """Plain-text audit log of the summary (fixed-width columns)."""
    s = summary
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    rows = [
        ("Garden beds", f"{s['total_beds']} ({s['total_area_sqm']} m2)"),
        ("Plantings", s["total_plantings"]),
        ("Plants", s["total_plants"]),
        ("Active", s["active_plantings"]),
        ("Harvested", s["harvested_plantings"]),
        ("Failed", s["failed_plantings"]),
        ("Planned", s["planned_plantings"]),
        ("Total yield (kg)", s["total_yield_kg"]),
        ("Avg yield/harvest (kg)", s["avg_yield_per_harvest_kg"]),
        ("Yield per m2 (kg)", s["yield_per_sqm"]),
        ("Success rate (%)", s["success_rate_pct"]),
        ("On-time harvests (%)", s["on_time_rate_pct"]),
        ("Overdue", s["overdue_count"]),
        ("Due soon", s["due_soon_count"]),
    ]
    out = ["=" * 60, "COMMUNITY GARDEN PLANNER - AUDIT LOG", f"Generated: {stamp}", "=" * 60]
    out += [f"{label:<28}| {value}" for label, value in rows]
    out += ["-" * 60, "WARNINGS"]
    out += [f"[{w.level.upper():<8}] {w.record_id:<6} {w.message}" for w in s["warnings"]] or ["(none)"]
    out.append("=" * 60)
    return "\n".join(out) + "\n"


def summary_csv(summary: dict) -> str:
    """Standardised metric,value CSV report."""
    rows = []
    for key, value in summary.items():
        if isinstance(value, (int, float, str)):
            rows.append({"section": "overall", "metric": key, "value": value})
    for cat, v in summary["by_category"].items():
        for k, val in v.items():
            rows.append({"section": f"category:{cat}", "metric": k, "value": val})
    for u in summary["bed_usage"]:
        rows += [
            {"section": f"bed:{u.bed.bed_id}", "metric": "active_plantings", "value": u.active_plantings},
            {"section": f"bed:{u.bed.bed_id}", "metric": "density_per_sqm", "value": u.density},
            {"section": f"bed:{u.bed.bed_id}", "metric": "yield_kg", "value": u.total_yield_kg},
        ]
    return records_to_csv(rows, ["section", "metric", "value"])
