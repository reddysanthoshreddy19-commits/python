# 🌱 Community Garden Planner

*LocalImpact Challenge, Project #50: Environment & Sustainability*

A Python app for tracking **garden beds, plants, sowing dates and harvest notes**. It checks every entry before saving, stores data in local JSON/CSV files, works out harvest timing and warnings, and produces summary reports and Matplotlib charts.

There are two interfaces, and both use the same `core/` logic and the same data file:
- **Streamlit web app** (`app.py`): the main interface
- **Terminal menu** (`cli.py`): the menu-driven console the brief asks for

---

## Quick start

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate      Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt

streamlit run app.py        # web interface → opens http://localhost:8501
python cli.py               # terminal interface
python -m pytest -q         # run the 38 tests
python make_sample_data.py  # reset demo data (dates relative to today)
```

The app comes pre-loaded with a demo dataset of 8 beds and 46 plantings. You can also reload it at any time from **Data & settings → Load demo data**.

---

## Features vs. the brief

| Brief requirement | Where |
|---|---|
| Interactive interface | Streamlit app with 7 pages, plus `cli.py` with a numbered menu, ANSI colours, a branded banner and paginated tables |
| Defensive input validation | `core/validation.py`: required fields, regex for names/IDs, real-date parsing, numeric ranges, choice lists (case-insensitive), cross-field rules. Shared by the UI, CLI and importer |
| Core business logic | `core/logic.py`: expected harvest date, days left, growth %, status flag (OK / DUE / OVERDUE / CRITICAL / DONE / FAILED / PLANNED), bed density & yield per m² |
| Local persistence | `core/storage.py`: JSON store with atomic saves. A missing file creates a template; a corrupt file is backed up and replaced; bad individual records are skipped and reported |
| Query & search | `core/search.py`: multi-word keyword search plus filters for category, status, bed and sow-date range |
| Executive summary | `core/reports.py`: totals, averages, success rate, on-time rate, yield/m², by-category, by-bed, top crops, monthly trends |
| Visual plotting | `core/charts.py`: status, yield by category, yield/m² by bed (overcrowded beds in red), monthly sowings vs yield |
| ⭐ Multi-format export | Markdown report, plain-text audit log, CSV metrics, CSV data, JSON backup, PNG charts |
| ⭐ Threshold warnings | Overdue/critical harvests, missed sowing, overcrowded beds (>25 plants/m²), 0 kg harvests, suspiciously early harvests, empty beds |
| ⭐ GUI enhancement | Streamlit (in place of Tkinter/Textual) |
| ⭐ Bulk CSV import | `core/importer.py`: column check, dry-run preview, row-by-row error log, auto IDs |

### Validation rules
- **Plant / bed name:** 2–40 characters, must start with a letter
- **Category, status, sunlight, soil:** must come from the allowed list (`herb` is auto-corrected to `Herb`)
- **Bed:** must already exist
- **Sow date:** must be a real `YYYY-MM-DD` date. It can't be in the future unless the status is *Planned* (up to 365 days ahead)
- **Days to harvest:** whole number from 1 to 365. **Quantity:** 1 to 10,000. **Yield:** 0 to 5,000 kg. **Bed size:** 0.1 to 500 m²
- **Harvested** status needs a harvest date that is on or after the sow date and not in the future
- Any other status must have no harvest date and 0 yield
- **Notes:** 500 characters or fewer. Planting and bed IDs must be unique

---

## Project structure

```
garden_planner/
├── app.py                  Streamlit interface
├── cli.py                  Terminal menu interface
├── make_sample_data.py     Regenerates demo data
├── core/
│   ├── models.py           Bed / Planting dataclasses + allowed values
│   ├── validation.py       All input checks
│   ├── storage.py          JSON load/save, recovery, CSV helpers
│   ├── logic.py            Harvest timing, flags, bed usage, warnings
│   ├── search.py           Keyword + filter search
│   ├── reports.py          Summary metrics + MD/TXT/CSV exports
│   ├── charts.py           Matplotlib charts
│   ├── importer.py         Bulk CSV import with error log
│   └── sample_data.py      Demo dataset with edge cases
├── data/
│   ├── garden_data.json              live data file
│   ├── sample_beds.csv / sample_plantings.csv / sample_plantings.json
│   └── sample_import_with_errors.csv  10 rows, 8 deliberately invalid
└── tests/                  pytest: core logic + Streamlit AppTest
```

---

## Demo script (about 3 minutes)

1. **Launch:** run `streamlit run app.py`. The dashboard shows KPIs, alerts and 4 charts.
2. **Validation:** go to **Add planting**, leave the name blank, type `abc` in days and `0` in quantity, then click *Add*. Three clear errors appear. Fix them and save; a success message shows the expected harvest date.
3. **Search:** on **Plantings**, search `tomato` or filter Category = Herb. Edit a record and mark it Harvested.
4. **Analytics:** return to **Dashboard**. The metrics, alerts and charts reflect the change.
5. **Bulk import:** on **Bulk import**, upload `data/sample_import_with_errors.csv`. The preview shows 2 valid and 8 rejected rows, each with its reason.
6. **Persistence:** stop the app (Ctrl+C) and run it again (or use **Data & settings → Reload**). Everything is still there.
7. **Export:** on **Reports & export**, download the Markdown report and a chart PNG.
8. *(Optional)* Run `python cli.py` to show the same data in the terminal menu.

You can also demonstrate recovery from a corrupted file: type some garbage into `data/garden_data.json` and restart. The app warns you, backs up the bad file and starts with a clean one.
