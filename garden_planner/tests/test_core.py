"""Tests for validation, logic, storage, search, reports and import.
Run:  python -m pytest -q
"""

import json
from datetime import date, timedelta

import pytest

from core.importer import import_beds_csv, import_plantings_csv
from core.logic import expected_harvest_date, find_warnings, health_flag
from core.models import Planting
from core.reports import compute_summary, summary_csv, summary_markdown, summary_text
from core.sample_data import broken_rows_csv, build_sample, load_sample_into
from core.search import search_plantings
from core.storage import GardenStore
from core.validation import validate_bed, validate_planting

TODAY = date(2026, 6, 15)


@pytest.fixture
def store(tmp_path):
    s = GardenStore(tmp_path / "data.json")
    load_sample_into(s, TODAY)
    return s


def raw_planting(**over):
    base = {"planting_id": "P900", "bed_id": "B001", "plant_name": "Tomato", "category": "Vegetable",
            "sow_date": "2026-05-01", "days_to_harvest": "75", "quantity": "5", "status": "Growing"}
    base.update(over)
    return base


# ---- validation ---------------------------------------------------------

def test_valid_planting_passes():
    p, errors = validate_planting(raw_planting(), {"B001"}, today=TODAY)
    assert errors == [] and p.days_to_harvest == 75


@pytest.mark.parametrize("field,value,fragment", [
    ("plant_name", "", "required"),
    ("plant_name", "1abc", "start with a letter"),
    ("category", "Spice", "not valid"),
    ("bed_id", "B999", "does not exist"),
    ("sow_date", "2026-02-30", "real date"),
    ("sow_date", "15/05/2026", "YYYY-MM-DD"),
    ("sow_date", "2026-07-01", "future"),
    ("days_to_harvest", "abc", "whole number"),
    ("days_to_harvest", "0", "between 1 and 365"),
    ("days_to_harvest", "7.5", "whole number"),
    ("days_to_harvest", "inf", "whole number"),
    ("quantity", "nan", "whole number"),
    ("quantity", "-3", "between"),
    ("yield_kg", "2", "Yield must be 0"),
    ("notes", "x" * 501, "500 characters"),
])
def test_invalid_planting_fields(field, value, fragment):
    _, errors = validate_planting(raw_planting(**{field: value}), {"B001"}, today=TODAY)
    assert any(fragment in e for e in errors), errors


def test_harvested_rules():
    _, errs = validate_planting(raw_planting(status="Harvested"), {"B001"}, today=TODAY)
    assert any("Harvest date is required" in e for e in errs)
    _, errs = validate_planting(raw_planting(status="Harvested", harvest_date="2026-04-01"), {"B001"},
                                today=TODAY)
    assert any("before the sow date" in e for e in errs)
    p, errs = validate_planting(raw_planting(status="Harvested", harvest_date="2026-06-10", yield_kg="4.5"),
                                {"B001"}, today=TODAY)
    assert not errs and p.yield_kg == 4.5


def test_planned_may_be_in_future_and_case_is_normalised():
    p, errs = validate_planting(raw_planting(status="planned", category="herb", sow_date="2026-08-01"),
                                {"B001"}, today=TODAY)
    assert not errs and p.status == "Planned" and p.category == "Herb"


def test_duplicate_ids_rejected():
    _, errs = validate_planting(raw_planting(), {"B001"}, existing_ids={"P900"}, today=TODAY)
    assert any("already exists" in e for e in errs)
    _, errs = validate_bed({"bed_id": "B001", "name": "X bed", "size_sqm": "2", "sunlight": "Full Sun",
                            "soil_type": "Loam"}, existing_ids={"B001"})
    assert any("already exists" in e for e in errs)


def test_bed_validation():
    _, errs = validate_bed({"bed_id": "B9", "name": "Ok", "size_sqm": "0", "sunlight": "Moon",
                            "soil_type": "Rock"})
    assert len(errs) == 3


# ---- logic --------------------------------------------------------------

def make(status="Growing", sow_offset=10, days=30, **kw):
    return Planting("P1", "B001", "Tomato", "Vegetable", "", TODAY - timedelta(days=sow_offset), days, 3,
                    status, **kw)


def test_flags():
    assert health_flag(make(sow_offset=10, days=30), TODAY) == "OK"
    assert health_flag(make(sow_offset=25, days=30), TODAY) == "DUE"
    assert health_flag(make(sow_offset=35, days=30), TODAY) == "OVERDUE"
    assert health_flag(make(sow_offset=60, days=30), TODAY) == "CRITICAL"
    assert health_flag(make(status="Planned", sow_offset=-5), TODAY) == "PLANNED"
    assert health_flag(make(status="Planned", sow_offset=5), TODAY) == "OVERDUE"
    assert expected_harvest_date(make(sow_offset=10, days=30)) == TODAY + timedelta(days=20)


def test_warnings_include_overcrowding(store):
    warnings = find_warnings(list(store.beds.values()), list(store.plantings.values()), TODAY)
    assert any("overcrowded" in w.message for w in warnings)
    assert any("yield is 0" in w.message for w in warnings)


# ---- storage ------------------------------------------------------------

def test_persistence_roundtrip(store):
    again = GardenStore(store.path)
    assert len(again.plantings) == len(store.plantings) == 46
    assert again.plantings["P001"] == store.plantings["P001"]


def test_missing_file_creates_template(tmp_path):
    s = GardenStore(tmp_path / "new" / "data.json")
    assert s.path.exists() and not s.plantings and "created" in s.load_messages[0]


@pytest.mark.parametrize("content", ["{not json", "[]", '{"beds": 5}', ""])
def test_corrupt_file_is_backed_up(tmp_path, content):
    path = tmp_path / "data.json"
    path.write_text(content)
    s = GardenStore(path)
    assert "corrupted" in s.load_messages[0]
    assert list(tmp_path.glob("data.corrupt-*.json"))
    assert json.loads(path.read_text())["beds"] == []


def test_bad_records_skipped(tmp_path):
    path = tmp_path / "data.json"
    beds, plantings = build_sample(TODAY)
    data = {"beds": [beds[0].to_dict(), {"bed_id": "B2"}],
            "plantings": [plantings[0].to_dict() | {"bed_id": "B001"}, {"planting_id": "P2", "sow_date": "bad"}]}
    path.write_text(json.dumps(data))
    s = GardenStore(path)
    assert len(s.beds) == 1 and len(s.plantings) == 1 and len(s.load_messages) == 2


def test_delete_bed_cascades(store):
    count = sum(1 for p in store.plantings.values() if p.bed_id == "B007")
    assert store.delete_bed("B007") == count
    assert "B007" not in GardenStore(store.path).beds


# ---- search -------------------------------------------------------------

def test_search(store):
    allp = list(store.plantings.values())
    assert all(p.category == "Herb" for p in search_plantings(allp, categories=["Herb"]))
    toms = search_plantings(allp, keyword="tomato")
    assert toms and all("tomato" in p.plant_name.lower() for p in toms)
    assert search_plantings(allp, keyword="zzzz") == []
    assert len(search_plantings(allp)) == len(allp)


# ---- reports ------------------------------------------------------------

def test_summary_and_exports(store):
    beds, plantings = list(store.beds.values()), list(store.plantings.values())
    s = compute_summary(beds, plantings, TODAY)
    assert s["total_plantings"] == 46 and s["total_beds"] == 8
    assert s["total_yield_kg"] == round(sum(p.yield_kg for p in plantings if p.status == "Harvested"), 2)
    assert sum(s["by_status"].values()) == 46
    assert "# Community Garden Planner" in summary_markdown(s, plantings, TODAY)
    assert "AUDIT LOG" in summary_text(s)
    assert summary_csv(s).startswith("section,metric,value")


def test_empty_summary_has_no_division_errors():
    s = compute_summary([], [], TODAY)
    assert s["success_rate_pct"] == 0 and s["avg_yield_per_harvest_kg"] == 0


# ---- import -------------------------------------------------------------

def test_import_with_errors(store):
    result = import_plantings_csv(broken_rows_csv(TODAY), store, today=TODAY)
    assert result.total_rows == 10 and result.imported == 2 and result.rejected == 8
    assert "X001" in store.plantings and "X010" in store.plantings


def test_import_dry_run_does_not_save(store):
    before = len(store.plantings)
    import_plantings_csv(broken_rows_csv(TODAY), store, dry_run=True, today=TODAY)
    assert len(store.plantings) == before


def test_import_missing_columns(store):
    r = import_plantings_csv("name,colour\nx,y\n", store)
    assert r.fatal and "Missing required columns" in r.fatal
    assert import_beds_csv("", store).fatal
