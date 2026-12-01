"""Community Garden Planner - Streamlit interface.

Run with:   streamlit run app.py
"""

from __future__ import annotations

import io
import json
import os
from datetime import date, timedelta

import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

from core.charts import ALL_CHARTS
from core.importer import import_beds_csv, import_plantings_csv
from core.logic import expected_harvest_date, growth_progress, health_flag, timing_label
from core.models import CATEGORIES, SOIL_TYPES, STATUSES, SUNLIGHT_LEVELS
from core.reports import compute_summary, summary_csv, summary_markdown, summary_text
from core.sample_data import load_sample_into, sample_csv_files
from core.search import search_plantings
from core.storage import DEFAULT_DATA_FILE, GardenStore, beds_to_csv, plantings_to_csv
from core.validation import validate_bed, validate_planting

st.set_page_config(page_title="Community Garden Planner", page_icon="🌱", layout="wide")

FLAG_ICONS = {"OK": "🟢 OK", "DUE": "🟡 Due", "OVERDUE": "🟠 Overdue", "CRITICAL": "🔴 Critical",
              "DONE": "✅ Done", "FAILED": "❌ Failed", "PLANNED": "📅 Planned"}


# ---- state --------------------------------------------------------------

def get_store() -> GardenStore:
    if "store" not in st.session_state:
        path = os.environ.get("GARDEN_DATA_FILE", str(DEFAULT_DATA_FILE))
        st.session_state.store = GardenStore(path)
    return st.session_state.store


def flash(kind: str, message: str) -> None:
    """Show a message after the next rerun (st.rerun clears the page)."""
    st.session_state.setdefault("flash", []).append((kind, message))


def show_flash() -> None:
    for kind, message in st.session_state.pop("flash", []):
        getattr(st, kind)(message)


def plantings_df(plantings, today) -> pd.DataFrame:
    rows = []
    for p in plantings:
        rows.append({
            "ID": p.planting_id, "Plant": p.plant_name, "Variety": p.variety, "Category": p.category,
            "Bed": p.bed_id, "Qty": p.quantity, "Sown": p.sow_date,
            "Expected harvest": expected_harvest_date(p), "Status": p.status,
            "Indicator": FLAG_ICONS[health_flag(p, today)], "Timing": timing_label(p, today),
            "Progress": round(growth_progress(p, today) * 100),
            "Harvested on": p.harvest_date, "Yield kg": p.yield_kg,
            "Gardener": p.gardener, "Notes": p.notes,
        })
    return pd.DataFrame(rows)


def fig_png(fig) -> bytes:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=150, bbox_inches="tight")
    plt.close(fig)
    return buf.getvalue()


def show_fig(container, fig) -> None:
    container.pyplot(fig)
    plt.close(fig)


# ---- planting form (shared by Add and Edit) ------------------------------

def planting_form(store: GardenStore, existing=None, key="add"):
    bed_ids = sorted(store.beds)
    if not bed_ids:
        st.warning("Add a garden bed first (Beds page) before recording plantings.")
        return

    e = existing
    with st.form(f"planting_form_{key}", clear_on_submit=(existing is None)):
        c1, c2, c3 = st.columns(3)
        pid = c1.text_input("Planting ID", value=e.planting_id if e else store.next_planting_id(),
                            disabled=e is not None)
        plant_name = c2.text_input("Plant name *", value=e.plant_name if e else "",
                                   placeholder="e.g. Tomato")
        variety = c3.text_input("Variety", value=e.variety if e else "", placeholder="e.g. Cherry")

        c1, c2, c3 = st.columns(3)
        category = c1.selectbox("Category *", CATEGORIES,
                                index=CATEGORIES.index(e.category) if e else 0)
        bed_labels = [f"{b} - {store.beds[b].name}" for b in bed_ids]
        bed_choice = c2.selectbox("Bed *", bed_labels, index=bed_ids.index(e.bed_id) if e else 0)
        status = c3.selectbox("Status *", STATUSES, index=STATUSES.index(e.status) if e else 1)

        c1, c2, c3 = st.columns(3)
        sow_date = c1.date_input("Sow date *", value=e.sow_date if e else date.today(),
                                 min_value=date(1990, 1, 1), max_value=date.today() + timedelta(days=800))
        # Free-text numbers on purpose: the validator catches bad input and explains why
        days = c2.text_input("Days to harvest * (1-365)", value=str(e.days_to_harvest) if e else "",
                             placeholder="e.g. 75")
        qty = c3.text_input("Quantity (plants) * (1-10000)", value=str(e.quantity) if e else "",
                            placeholder="e.g. 6")

        c1, c2, c3 = st.columns(3)
        has_harvest = c1.checkbox("Harvested - record harvest date", value=bool(e and e.harvest_date))
        harvest_date = c1.date_input("Harvest date", value=(e.harvest_date if e and e.harvest_date
                                                            else date.today()),
                                     min_value=date(1990, 1, 1), max_value=date.today() + timedelta(days=800))
        yield_kg = c2.text_input("Yield (kg)", value=str(e.yield_kg) if e and e.yield_kg else "",
                                 placeholder="0")
        gardener = c3.text_input("Gardener", value=e.gardener if e else "")
        notes = st.text_area("Harvest / care notes", value=e.notes if e else "", max_chars=600)

        submitted = st.form_submit_button("💾 Save changes" if e else "➕ Add planting", type="primary")

    if not submitted:
        return

    raw = {
        "planting_id": pid, "bed_id": bed_ids[bed_labels.index(bed_choice)], "plant_name": plant_name,
        "category": category, "variety": variety, "sow_date": sow_date, "days_to_harvest": days,
        "quantity": qty, "status": status, "harvest_date": harvest_date if has_harvest else "",
        "yield_kg": yield_kg, "notes": notes, "gardener": gardener,
    }
    others = set(store.plantings) - ({e.planting_id} if e else set())
    planting, errors = validate_planting(raw, set(store.beds), existing_ids=others)
    if errors:
        st.error("**Please fix these problems:**\n\n" + "\n".join(f"- {x}" for x in errors))
        return
    if e:
        planting.created_on = e.created_on
        store.update_planting(planting)
        flash("success", f"Updated {planting.planting_id} ({planting.plant_name}).")
    else:
        store.add_planting(planting)
        flash("success", f"Added {planting.planting_id}: {planting.quantity} × {planting.plant_name} "
                         f"in {planting.bed_id}. Expected harvest {expected_harvest_date(planting)}.")
    st.rerun()


# ---- pages ---------------------------------------------------------------

def page_dashboard(store: GardenStore, today: date):
    st.title("🌱 Community Garden Planner")
    st.caption("Track garden beds, plants, sowing dates and harvests - all saved locally.")
    beds, plantings = list(store.beds.values()), list(store.plantings.values())
    if not plantings:
        st.info("No data yet. Add beds and plantings, or load the demo dataset from **Data & Settings**.")
    s = compute_summary(beds, plantings, today)

    c = st.columns(6)
    c[0].metric("Beds", s["total_beds"], f"{s['total_area_sqm']} m²", delta_color="off", delta_arrow="off")
    c[1].metric("Plantings", s["total_plantings"], f"{s['total_plants']} plants", delta_color="off", delta_arrow="off")
    c[2].metric("Growing now", s["active_plantings"])
    c[3].metric("Total yield", f"{s['total_yield_kg']} kg", f"{s['yield_per_sqm']} kg/m²", delta_color="off", delta_arrow="off")
    c[4].metric("Success rate", f"{s['success_rate_pct']}%", f"on time {s['on_time_rate_pct']}%",
                delta_color="off", delta_arrow="off")
    c[5].metric("Overdue", s["overdue_count"], f"{s['due_soon_count']} due soon", delta_color="off", delta_arrow="off")

    st.subheader("⚠️ Alerts")
    if not s["warnings"]:
        st.success("Everything is on track.")
    show = {"critical": st.error, "warning": st.warning, "info": st.info}
    for w in s["warnings"][:8]:
        show[w.level](f"**[{w.record_id}]** {w.message}")
    if len(s["warnings"]) > 8:
        with st.expander(f"Show all {len(s['warnings'])} alerts"):
            for w in s["warnings"][8:]:
                st.write(f"{w.level.upper()} · [{w.record_id}] {w.message}")

    st.subheader("📊 Charts")
    left, right = st.columns(2)
    show_fig(left, ALL_CHARTS["status"](s))
    show_fig(right, ALL_CHARTS["category_yield"](s))
    show_fig(left, ALL_CHARTS["bed_yield"](s))
    show_fig(right, ALL_CHARTS["monthly_trend"](s))

    st.subheader("🌾 Upcoming harvests (next 14 days)")
    upcoming = [p for p in plantings if p.status in ("Sown", "Growing")
                and 0 <= (expected_harvest_date(p) - today).days <= 14]
    if upcoming:
        df = plantings_df(sorted(upcoming, key=expected_harvest_date), today)
        st.dataframe(df[["ID", "Plant", "Bed", "Qty", "Expected harvest", "Timing", "Gardener"]],
                     hide_index=True, width="stretch")
    else:
        st.write("Nothing due in the next two weeks.")


def page_plantings(store: GardenStore, today: date):
    st.title("🔎 Plantings - search & manage")
    plantings = list(store.plantings.values())

    with st.container(border=True):
        c1, c2, c3, c4 = st.columns([2, 1.3, 1.3, 1.3])
        keyword = c1.text_input("Keyword", placeholder="plant, variety, notes, gardener, ID…")
        cats = c2.multiselect("Category", CATEGORIES)
        stats = c3.multiselect("Status", STATUSES)
        beds = c4.multiselect("Bed", sorted(store.beds))
        c1, c2, c3 = st.columns([1, 1, 2])
        use_dates = c3.checkbox("Filter by sow date range")
        d_from = c1.date_input("Sown from", value=today - timedelta(days=365), disabled=not use_dates)
        d_to = c2.date_input("Sown to", value=today + timedelta(days=365), disabled=not use_dates)

    results = search_plantings(plantings, keyword, cats, stats, beds,
                               d_from if use_dates else None, d_to if use_dates else None)
    st.write(f"**{len(results)}** of {len(plantings)} plantings match.")
    if results:
        df = plantings_df(results, today)
        st.dataframe(df, hide_index=True, width="stretch", height=420,
                     column_config={"Progress": st.column_config.ProgressColumn(
                         "Progress", min_value=0, max_value=100, format="%d%%")})
        st.download_button("⬇️ Download these results (CSV)", plantings_to_csv(results),
                           "search_results.csv", "text/csv")

    st.divider()
    st.subheader("✏️ Edit or delete a planting")
    if not plantings:
        return
    ids = sorted(store.plantings)
    choice = st.selectbox("Choose planting", ids,
                          format_func=lambda i: f"{i} - {store.plantings[i].plant_name} ({store.plantings[i].bed_id})")
    p = store.plantings[choice]
    tab_edit, tab_delete = st.tabs(["Edit", "Delete"])
    with tab_edit:
        planting_form(store, existing=p, key=f"edit_{choice}")
    with tab_delete:
        st.write(f"Delete **{p.planting_id} - {p.plant_name}** sown {p.sow_date}? This cannot be undone.")
        if st.checkbox("Yes, I'm sure", key=f"confirm_del_{choice}") and \
                st.button("🗑️ Delete planting", type="primary"):
            store.delete_planting(choice)
            flash("success", f"Deleted {choice}.")
            st.rerun()


def page_add(store: GardenStore, today: date):
    st.title("➕ Record a new planting")
    st.caption("Fields marked * are required. Every entry is checked before it is saved.")
    planting_form(store)


def page_beds(store: GardenStore, today: date):
    st.title("🪴 Garden beds")
    s = compute_summary(list(store.beds.values()), list(store.plantings.values()), today)
    if s["bed_usage"]:
        st.dataframe(pd.DataFrame([{
            "Bed": u.bed.bed_id, "Name": u.bed.name, "Location": u.bed.location, "Size m²": u.bed.size_sqm,
            "Sunlight": u.bed.sunlight, "Soil": u.bed.soil_type, "Active plantings": u.active_plantings,
            "Plants growing": u.active_plants, "Plants/m²": u.density,
            "Crowding": "⚠️ Overcrowded" if u.overcrowded else ("Empty" if not u.active_plantings else "OK"),
            "Yield kg": u.total_yield_kg, "Yield kg/m²": u.yield_per_sqm, "Notes": u.bed.notes,
        } for u in s["bed_usage"]]), hide_index=True, width="stretch")
    else:
        st.info("No beds yet - add your first one below.")

    st.subheader("Add a bed")
    with st.form("bed_form", clear_on_submit=True):
        c1, c2, c3 = st.columns(3)
        bed_id = c1.text_input("Bed ID *", value=store.next_bed_id())
        name = c2.text_input("Name *", placeholder="e.g. Sunny Corner")
        location = c3.text_input("Location", placeholder="e.g. North Plot")
        c1, c2, c3 = st.columns(3)
        size = c1.text_input("Size (m²) * (0.1-500)", placeholder="e.g. 6")
        sunlight = c2.selectbox("Sunlight *", SUNLIGHT_LEVELS)
        soil = c3.selectbox("Soil type *", SOIL_TYPES)
        notes = st.text_input("Notes")
        if st.form_submit_button("➕ Add bed", type="primary"):
            bed, errors = validate_bed({"bed_id": bed_id, "name": name, "location": location,
                                        "size_sqm": size, "sunlight": sunlight, "soil_type": soil,
                                        "notes": notes}, existing_ids=set(store.beds))
            if errors:
                st.error("**Please fix these problems:**\n\n" + "\n".join(f"- {x}" for x in errors))
            else:
                store.add_bed(bed)
                flash("success", f"Added bed {bed.bed_id} ({bed.name}).")
                st.rerun()

    if store.beds:
        st.subheader("Delete a bed")
        bid = st.selectbox("Bed", sorted(store.beds), format_func=lambda b: f"{b} - {store.beds[b].name}")
        count = sum(1 for p in store.plantings.values() if p.bed_id == bid)
        st.caption(f"This bed has {count} planting record(s); they will be deleted too.")
        if st.checkbox("Yes, delete this bed and its plantings", key=f"del_bed_{bid}") and \
                st.button("🗑️ Delete bed", type="primary"):
            removed = store.delete_bed(bid)
            flash("success", f"Deleted bed {bid} and {removed} planting(s).")
            st.rerun()


def page_reports(store: GardenStore, today: date):
    st.title("📄 Reports & export")
    beds, plantings = list(store.beds.values()), list(store.plantings.values())
    s = compute_summary(beds, plantings, today)
    md = summary_markdown(s, plantings, today)
    stamp = today.strftime("%Y%m%d")

    st.subheader("Download")
    c = st.columns(3)
    c[0].download_button("📝 Markdown report", md, f"garden_report_{stamp}.md", "text/markdown",
                         width="stretch")
    c[1].download_button("📃 Plain-text audit log", summary_text(s), f"garden_audit_{stamp}.txt",
                         "text/plain", width="stretch")
    c[2].download_button("📊 Summary metrics (CSV)", summary_csv(s), f"garden_summary_{stamp}.csv",
                         "text/csv", width="stretch")
    c = st.columns(3)
    c[0].download_button("🌱 All plantings (CSV)", plantings_to_csv(plantings), "plantings.csv", "text/csv",
                         width="stretch")
    c[1].download_button("🪴 All beds (CSV)", beds_to_csv(beds), "beds.csv", "text/csv",
                         width="stretch")
    c[2].download_button("💾 Full backup (JSON)", json.dumps(store.to_dict(), indent=2), "garden_backup.json",
                         "application/json", width="stretch")

    st.subheader("Charts (PNG)")
    cols = st.columns(4)
    for col, (name, fn) in zip(cols, ALL_CHARTS.items()):
        col.download_button(f"🖼️ {name.replace('_', ' ')}", fig_png(fn(s)), f"chart_{name}.png", "image/png",
                            width="stretch")

    st.subheader("Preview")
    st.markdown(md)


def page_import(store: GardenStore, today: date):
    st.title("📥 Bulk import from CSV")
    st.write("Upload a CSV of **beds** or **plantings**. Every row is validated; good rows are imported "
             "and bad rows are listed with the reason. Import beds before plantings.")

    kind = st.radio("What does the file contain?", ["Plantings", "Beds"], horizontal=True)
    up = st.file_uploader("CSV file", type=["csv"])
    with st.expander("Need a file to try? Download samples"):
        for fname, content in sample_csv_files(today).items():
            st.download_button(fname, content, fname, "text/csv", key=f"dl_{fname}")

    if up is None:
        return
    try:
        text = up.getvalue().decode("utf-8")
    except UnicodeDecodeError:
        st.error("The file is not UTF-8 text. Save it as 'CSV UTF-8' and try again.")
        return

    importer = import_plantings_csv if kind == "Plantings" else import_beds_csv
    preview = importer(text, store, dry_run=True)
    if preview.fatal:
        st.error(preview.fatal)
        return
    c = st.columns(3)
    c[0].metric("Rows in file", preview.total_rows)
    c[1].metric("Valid", preview.imported)
    c[2].metric("Rejected", preview.rejected)
    if preview.errors:
        st.dataframe(pd.DataFrame([{"Row": r, "ID": i, "Problem": msg}
                                   for r, i, msgs in preview.errors for msg in msgs]),
                     hide_index=True, width="stretch")
        st.download_button("⬇️ Download error log", preview.log_text(), "import_errors.log", "text/plain")
    if preview.imported and st.button(f"✅ Import {preview.imported} valid row(s)", type="primary"):
        result = importer(text, store)
        flash("success", f"Imported {result.imported} {kind.lower()}; {result.rejected} row(s) skipped.")
        st.rerun()


def page_data(store: GardenStore, today: date):
    st.title("⚙️ Data & settings")
    st.write(f"Data file: `{store.path}`")
    st.write(f"Currently holding **{len(store.beds)}** beds and **{len(store.plantings)}** plantings.")

    c1, c2, c3 = st.columns(3)
    with c1.container(border=True):
        st.markdown("**Reload from disk**")
        st.caption("Re-reads the saved file - proves data survives a restart.")
        if st.button("🔄 Reload"):
            store.load()
            flash("success", "Reloaded from disk.")
            st.rerun()
    with c2.container(border=True):
        st.markdown("**Load demo dataset**")
        st.caption("8 beds and 46 plantings, dated relative to today. Replaces current data.")
        if st.checkbox("Replace my data", key="confirm_sample") and st.button("🌱 Load demo data"):
            load_sample_into(store, today)
            flash("success", "Demo data loaded.")
            st.rerun()
    with c3.container(border=True):
        st.markdown("**Clear all data**")
        st.caption("Removes every bed and planting.")
        if st.checkbox("I understand", key="confirm_clear") and st.button("🗑️ Clear everything"):
            store.beds.clear()
            store.plantings.clear()
            store.save()
            flash("success", "All data cleared.")
            st.rerun()


PAGES = {
    "📊 Dashboard": page_dashboard,
    "➕ Add planting": page_add,
    "🔎 Plantings": page_plantings,
    "🪴 Beds": page_beds,
    "📄 Reports & export": page_reports,
    "📥 Bulk import": page_import,
    "⚙️ Data & settings": page_data,
}


def main():
    store = get_store()
    today = date.today()
    with st.sidebar:
        st.markdown("## 🌱 Garden Planner")
        page = st.radio("Go to", list(PAGES), label_visibility="collapsed")
        st.divider()
        st.caption(f"Today: {today:%d %b %Y}")
        st.caption(f"{len(store.beds)} beds · {len(store.plantings)} plantings")
    for msg in store.load_messages:
        st.warning(msg)
    store.load_messages = []
    show_flash()
    PAGES[page](store, today)


main()
