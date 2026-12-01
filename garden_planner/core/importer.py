"""Bulk CSV import with automatic format checks and a row-by-row error log.

Each row goes through the same validators used by the UI, so a bad row is
rejected with clear reasons while good rows are imported.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from datetime import date

from .storage import BED_FIELDS, PLANTING_FIELDS, GardenStore
from .validation import validate_bed, validate_planting

REQUIRED_PLANTING_COLUMNS = {"bed_id", "plant_name", "category", "sow_date",
                             "days_to_harvest", "quantity", "status"}
REQUIRED_BED_COLUMNS = {"bed_id", "name", "size_sqm", "sunlight", "soil_type"}


@dataclass
class ImportResult:
    kind: str
    total_rows: int = 0
    imported: int = 0
    errors: list[tuple[int, str, list[str]]] = field(default_factory=list)  # (row no, id, reasons)
    fatal: str | None = None

    @property
    def rejected(self) -> int:
        return len(self.errors)

    def log_text(self) -> str:
        lines = [f"Import of {self.kind}: {self.total_rows} rows, {self.imported} imported, "
                 f"{self.rejected} rejected."]
        if self.fatal:
            lines.append(f"FATAL: {self.fatal}")
        for row_no, rid, reasons in self.errors:
            for r in reasons:
                lines.append(f"Row {row_no} ({rid or 'no id'}): {r}")
        return "\n".join(lines)


def _read_csv(text: str):
    text = text.lstrip("﻿")  # strip Excel BOM
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ValueError("File is empty or has no header row.")
    reader.fieldnames = [h.strip().lower().replace(" ", "_") for h in reader.fieldnames]
    return reader


def import_beds_csv(text: str, store: GardenStore, dry_run: bool = False) -> ImportResult:
    result = ImportResult("beds")
    try:
        reader = _read_csv(text)
    except (ValueError, csv.Error) as exc:
        result.fatal = str(exc)
        return result
    missing = REQUIRED_BED_COLUMNS - set(reader.fieldnames)
    if missing:
        result.fatal = f"Missing required columns: {', '.join(sorted(missing))}. Expected: {', '.join(BED_FIELDS)}"
        return result

    seen = set(store.beds)
    for row_no, row in enumerate(reader, start=2):  # row 1 is the header
        result.total_rows += 1
        bed, errs = validate_bed(row, existing_ids=seen)
        if errs:
            result.errors.append((row_no, (row.get("bed_id") or "").strip(), errs))
            continue
        seen.add(bed.bed_id)
        if not dry_run:
            store.beds[bed.bed_id] = bed
        result.imported += 1
    if not dry_run and result.imported:
        store.save()
    return result


def import_plantings_csv(text: str, store: GardenStore, dry_run: bool = False,
                         today: date | None = None) -> ImportResult:
    result = ImportResult("plantings")
    try:
        reader = _read_csv(text)
    except (ValueError, csv.Error) as exc:
        result.fatal = str(exc)
        return result
    missing = REQUIRED_PLANTING_COLUMNS - set(reader.fieldnames)
    if missing:
        result.fatal = (f"Missing required columns: {', '.join(sorted(missing))}. "
                        f"Expected: {', '.join(PLANTING_FIELDS)}")
        return result

    seen = set(store.plantings)
    bed_ids = set(store.beds)
    next_num = len(seen) + 1
    for row_no, row in enumerate(reader, start=2):
        result.total_rows += 1
        if not (row.get("planting_id") or "").strip():  # auto-assign missing IDs
            while f"P{next_num:03d}" in seen:
                next_num += 1
            row["planting_id"] = f"P{next_num:03d}"
        p, errs = validate_planting(row, bed_ids, existing_ids=seen, today=today)
        if errs:
            result.errors.append((row_no, row.get("planting_id", ""), errs))
            continue
        seen.add(p.planting_id)
        if not dry_run:
            store.plantings[p.planting_id] = p
        result.imported += 1
    if not dry_run and result.imported:
        store.save()
    return result
