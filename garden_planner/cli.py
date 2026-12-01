"""Community Garden Planner - terminal (menu-driven) interface.

Run with:   python cli.py
Uses the same core modules as the Streamlit app, so data is shared.
"""

from __future__ import annotations

import os
import sys
from datetime import date
from pathlib import Path

from core.logic import expected_harvest_date, health_flag, timing_label
from core.models import CATEGORIES, SOIL_TYPES, STATUSES, SUNLIGHT_LEVELS
from core.reports import compute_summary, summary_csv, summary_markdown, summary_text
from core.search import search_plantings
from core.storage import DEFAULT_DATA_FILE, GardenStore
from core.validation import (validate_bed, validate_choice, validate_date, validate_float,
                             validate_int, validate_name, validate_planting)

EXPORT_DIR = Path(__file__).resolve().parent / "exports"
PAGE_SIZE = 15

# ---- ANSI colours (disabled automatically when not a real terminal) ------
USE_COLOR = sys.stdout.isatty() and os.environ.get("NO_COLOR") is None


def c(text, code):
    return f"\033[{code}m{text}\033[0m" if USE_COLOR else str(text)


GREEN, YELLOW, RED, CYAN, BOLD, DIM = "32", "33", "31", "36", "1", "2"
FLAG_COLORS = {"OK": GREEN, "DUE": YELLOW, "OVERDUE": YELLOW, "CRITICAL": RED, "DONE": GREEN,
               "FAILED": RED, "PLANNED": CYAN}


# ---- centralised input wrappers: loop until the value is valid ----------

def ask(prompt, validator, *args, allow_blank=False, default=None, **kwargs):
    hint = f" [{default}]" if default not in (None, "") else ""
    while True:
        raw = input(f"  {prompt}{hint}: ").strip()
        if raw == "" and default not in (None, ""):
            raw = str(default)
        if raw == "" and allow_blank:
            return ""
        value, err = validator(raw, *args, **kwargs)
        if err is None:
            return value
        print(c(f"    ✗ {err}", RED))


def ask_choice(prompt, choices, default=None):
    print(c(f"  {prompt}: ", BOLD) + " | ".join(f"{i}) {ch}" for i, ch in enumerate(choices, 1)))
    while True:
        raw = input(f"  Choose 1-{len(choices)} or type a name" + (f" [{default}]" if default else "") + ": ").strip()
        if raw == "" and default:
            return default
        if raw.isdigit() and 1 <= int(raw) <= len(choices):
            return choices[int(raw) - 1]
        value, err = validate_choice(raw, choices, prompt)
        if err is None:
            return value
        print(c(f"    ✗ {err}", RED))


def confirm(prompt) -> bool:
    return input(f"  {prompt} (y/n): ").strip().lower() in ("y", "yes")


def pause():
    input(c("\n  Press Enter to continue…", DIM))


# ---- table printing with fixed widths + pagination ------------------------

def print_table(headers, rows, widths):
    line = "+".join("-" * (w + 2) for w in widths)
    fmt = lambda cells: "|".join(f" {str(v)[:w]:<{w}} " for v, w in zip(cells, widths))  # noqa: E731
    print("  " + c(fmt(headers), BOLD))
    print("  " + line)
    for i, r in enumerate(rows, 1):
        print("  " + fmt(r))
        if i % PAGE_SIZE == 0 and i < len(rows):
            if input(c(f"  -- {i}/{len(rows)} shown. Enter for more, q to stop -- ", DIM)).lower() == "q":
                break


def show_plantings(plantings, today):
    if not plantings:
        print(c("  No plantings found.", YELLOW))
        return
    rows = []
    for p in plantings:
        flag = health_flag(p, today)
        rows.append([p.planting_id, p.plant_name, p.bed_id, p.category, p.quantity, p.sow_date,
                     p.status, c(f"{flag:<8}", FLAG_COLORS[flag]), timing_label(p, today), p.yield_kg])
    print_table(["ID", "Plant", "Bed", "Category", "Qty", "Sown", "Status", "Flag", "Timing", "Kg"],
                rows, [5, 16, 4, 11, 4, 10, 9, 8 if not USE_COLOR else 17, 22, 6])


# ---- menu actions -----------------------------------------------------------

def add_bed(store: GardenStore, today):
    print(c("\n  ➕ New garden bed", BOLD))
    raw = {
        "bed_id": store.next_bed_id(),
        "name": ask("Bed name", validate_name, "Bed name"),
        "location": input("  Location (optional): "),
        "size_sqm": ask("Size in m² (0.1-500)", validate_float, "Size", 0.1, 500),
        "sunlight": ask_choice("Sunlight", SUNLIGHT_LEVELS),
        "soil_type": ask_choice("Soil type", SOIL_TYPES),
        "notes": input("  Notes (optional): "),
    }
    bed, errors = validate_bed(raw, set(store.beds))
    if errors:
        print(c("  ✗ " + "; ".join(errors), RED))
        return
    store.add_bed(bed)
    print(c(f"  ✓ Saved bed {bed.bed_id} - {bed.name}", GREEN))


def add_planting(store: GardenStore, today):
    if not store.beds:
        print(c("  Add a bed first.", YELLOW))
        return
    print(c("\n  ➕ New planting", BOLD))
    for b in store.beds.values():
        print(c(f"    {b.bed_id}: {b.name} ({b.size_sqm} m², {b.sunlight})", DIM))
    bed_id = ask_choice("Bed", sorted(store.beds))
    name = ask("Plant name", validate_name, "Plant name")
    category = ask_choice("Category", CATEGORIES)
    variety = input("  Variety (optional): ")
    status = ask_choice("Status", STATUSES, default="Sown")
    future = 365 if status == "Planned" else 0
    sow = ask("Sow date YYYY-MM-DD", validate_date, "Sow date", default=today.isoformat(),
              allow_future_days=future)
    days = ask("Days to harvest (1-365)", validate_int, "Days to harvest", 1, 365)
    qty = ask("Number of plants (1-10000)", validate_int, "Quantity", 1, 10000)
    harvest, yld = "", ""
    if status == "Harvested":
        harvest = ask("Harvest date YYYY-MM-DD", validate_date, "Harvest date", default=today.isoformat())
        yld = ask("Yield in kg (0-5000)", validate_float, "Yield", 0, 5000)
    notes = input("  Notes (optional): ")
    gardener = input("  Gardener (optional): ")

    raw = {"planting_id": store.next_planting_id(), "bed_id": bed_id, "plant_name": name,
           "category": category, "variety": variety, "sow_date": sow, "days_to_harvest": days,
           "quantity": qty, "status": status, "harvest_date": harvest, "yield_kg": yld,
           "notes": notes, "gardener": gardener}
    p, errors = validate_planting(raw, set(store.beds), set(store.plantings), today)
    if errors:
        print(c("  ✗ Not saved:", RED))
        for e in errors:
            print(c(f"    - {e}", RED))
        return
    store.add_planting(p)
    print(c(f"  ✓ Saved {p.planting_id}. Expected harvest: {expected_harvest_date(p)}", GREEN))


def record_harvest(store: GardenStore, today):
    active = [p for p in store.plantings.values() if p.status in ("Sown", "Growing")]
    show_plantings(sorted(active, key=expected_harvest_date), today)
    if not active:
        return
    ids = {p.planting_id for p in active}
    pid = ask("Planting ID to harvest", lambda v: (v.upper(), None) if v.upper() in ids
              else (None, f"'{v}' is not an active planting ID."))
    p = store.plantings[pid]
    hd = ask("Harvest date YYYY-MM-DD", validate_date, "Harvest date", default=today.isoformat())
    if hd < p.sow_date:
        print(c("  ✗ Harvest date cannot be before the sow date.", RED))
        return
    p.harvest_date = hd
    p.yield_kg = ask("Yield in kg (0-5000)", validate_float, "Yield", 0, 5000)
    note = input("  Harvest note (optional): ").strip()
    if note:
        p.notes = (p.notes + " | " if p.notes else "") + note
    p.status = "Harvested"
    store.update_planting(p)
    print(c(f"  ✓ {p.plant_name} harvested: {p.yield_kg} kg", GREEN))


def search(store: GardenStore, today):
    print(c("\n  🔎 Search (leave blank to skip a filter)", BOLD))
    kw = input("  Keyword: ")
    cat = input(f"  Category ({', '.join(CATEGORIES)}): ").strip()
    st = input(f"  Status ({', '.join(STATUSES)}): ").strip()
    cats = [validate_choice(cat, CATEGORIES, "Category")[0]] if cat else None
    stats = [validate_choice(st, STATUSES, "Status")[0]] if st else None
    if cat and cats == [None]:
        print(c("  Unknown category - ignored.", YELLOW))
        cats = None
    if st and stats == [None]:
        print(c("  Unknown status - ignored.", YELLOW))
        stats = None
    results = search_plantings(list(store.plantings.values()), kw, cats, stats)
    print(f"\n  {len(results)} result(s)")
    show_plantings(results, today)


def summary(store: GardenStore, today):
    s = compute_summary(list(store.beds.values()), list(store.plantings.values()), today)
    print()
    print(summary_text(s))
    print(c("  Yield by category", BOLD))
    top = max([v["yield_kg"] for v in s["by_category"].values()] or [1]) or 1
    for cat, v in s["by_category"].items():
        bar = "█" * int(30 * v["yield_kg"] / top)
        print(f"  {cat:<12} {c(bar, GREEN)} {v['yield_kg']} kg")


def export(store: GardenStore, today):
    import matplotlib.pyplot as plt

    from core.charts import ALL_CHARTS
    from core.storage import plantings_to_csv

    EXPORT_DIR.mkdir(exist_ok=True)
    beds, plantings = list(store.beds.values()), list(store.plantings.values())
    s = compute_summary(beds, plantings, today)
    stamp = today.strftime("%Y%m%d")
    files = {
        f"garden_report_{stamp}.md": summary_markdown(s, plantings, today),
        f"garden_audit_{stamp}.txt": summary_text(s),
        f"garden_summary_{stamp}.csv": summary_csv(s),
        f"plantings_{stamp}.csv": plantings_to_csv(plantings),
    }
    for name, content in files.items():
        (EXPORT_DIR / name).write_text(content, encoding="utf-8")
    for name, fn in ALL_CHARTS.items():
        fig = fn(s)
        fig.savefig(EXPORT_DIR / f"chart_{name}_{stamp}.png", dpi=150, bbox_inches="tight")
        plt.close(fig)
    print(c(f"  ✓ Exported {len(files) + len(ALL_CHARTS)} files to {EXPORT_DIR}", GREEN))


def bulk_import(store: GardenStore, today):
    from core.importer import import_beds_csv, import_plantings_csv

    kind = ask_choice("Import", ["Beds", "Plantings"])
    path = Path(input("  Path to CSV file: ").strip().strip('"'))
    try:
        text = path.read_text(encoding="utf-8")
    except (FileNotFoundError, IsADirectoryError, UnicodeDecodeError, PermissionError) as exc:
        print(c(f"  ✗ Could not read file: {exc.__class__.__name__}", RED))
        return
    result = (import_beds_csv if kind == "Beds" else import_plantings_csv)(text, store)
    print(result.log_text())


def list_beds(store: GardenStore, today):
    from core.logic import bed_usage

    rows = []
    for b in store.beds.values():
        u = bed_usage(b, list(store.plantings.values()))
        rows.append([b.bed_id, b.name, b.location, b.size_sqm, b.sunlight, u.active_plantings,
                     u.density, "OVERCROWDED" if u.overcrowded else "", u.total_yield_kg])
    print_table(["ID", "Name", "Location", "m²", "Sun", "Active", "Pl/m²", "Warn", "Kg"], rows,
                [5, 16, 15, 5, 13, 6, 6, 11, 6])


MENU = [
    ("List plantings", lambda s, t: show_plantings(sorted(s.plantings.values(), key=lambda p: p.sow_date), t)),
    ("List beds", list_beds),
    ("Add a planting", add_planting),
    ("Add a bed", add_bed),
    ("Record a harvest", record_harvest),
    ("Search & filter", search),
    ("Executive summary & warnings", summary),
    ("Export reports + charts", export),
    ("Bulk import CSV", bulk_import),
]


def banner(store):
    print(c(r"""
   ____                _              ___ _
  / ___| __ _ _ __ __| | ___ _ __   | _ \ |__ _ _ _  _ _  ___ _ _
 | |  _ / _` | '__/ _` |/ _ \ '_ \  |  _/ / _` | ' \| ' \/ -_) '_|
 | |_| | (_| | | | (_| |  __/ | | | |_| |_\__,_|_||_|_||_\___|_|
  \____|\__,_|_|  \__,_|\___|_| |_|   Community Garden Planner 🌱
""", GREEN))
    print(c(f"  Data: {store.path.name} - {len(store.beds)} beds, {len(store.plantings)} plantings", DIM))
    for m in store.load_messages:
        print(c(f"  ! {m}", YELLOW))


def main():
    store = GardenStore(os.environ.get("GARDEN_DATA_FILE", str(DEFAULT_DATA_FILE)))
    banner(store)
    while True:
        today = date.today()
        s = compute_summary(list(store.beds.values()), list(store.plantings.values()), today)
        alert = s["overdue_count"]
        print(c("\n  ── MAIN MENU ──", BOLD) + (c(f"   ⚠ {alert} overdue", YELLOW) if alert else ""))
        for i, (label, _) in enumerate(MENU, 1):
            print(f"   {i}. {label}")
        print("   0. Save & exit")
        try:
            choice = input(c("\n  Select an option: ", CYAN)).strip()
            if choice == "0":
                store.save()
                print(c("  Saved. Happy gardening! 🌻", GREEN))
                return
            if not choice.isdigit() or not 1 <= int(choice) <= len(MENU):
                print(c(f"  ✗ Please enter a number from 0 to {len(MENU)}.", RED))
                continue
            MENU[int(choice) - 1][1](store, today)
            pause()
        except KeyboardInterrupt:
            print(c("\n  Cancelled - back to menu. (Choose 0 to exit.)", YELLOW))
        except EOFError:
            store.save()
            return


if __name__ == "__main__":
    main()
