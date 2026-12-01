"""Local persistence: JSON as the main store, CSV for exports.

Robustness rules:
  * Missing file           -> a clean empty template is created.
  * Corrupt / invalid JSON -> the bad file is backed up (*.corrupt-<time>.json)
                              and a clean template is created.
  * Individual bad records -> skipped and reported, the rest still load.
  * Saves are atomic (write temp file, then replace) so a crash mid-save
    never leaves a half-written data file.
"""

from __future__ import annotations

import csv
import io
import json
import os
import shutil
import tempfile
from datetime import datetime
from pathlib import Path

from .models import Bed, Planting

SCHEMA_VERSION = 1
DEFAULT_DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "garden_data.json"

BED_FIELDS = ["bed_id", "name", "location", "size_sqm", "sunlight", "soil_type", "notes"]
PLANTING_FIELDS = ["planting_id", "bed_id", "plant_name", "category", "variety", "sow_date",
                   "days_to_harvest", "quantity", "status", "harvest_date", "yield_kg",
                   "notes", "gardener", "created_on"]


def empty_template() -> dict:
    return {"schema_version": SCHEMA_VERSION, "beds": [], "plantings": []}


class GardenStore:
    """Holds all beds and plantings in memory and syncs them to a JSON file."""

    def __init__(self, path: Path | str = DEFAULT_DATA_FILE):
        self.path = Path(path)
        self.beds: dict[str, Bed] = {}
        self.plantings: dict[str, Planting] = {}
        self.load_messages: list[str] = []  # warnings produced while loading
        self.load()

    # ---- loading --------------------------------------------------------
    def load(self) -> None:
        self.beds.clear()
        self.plantings.clear()
        self.load_messages = []

        if not self.path.exists():
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._write(empty_template())
            self.load_messages.append(f"No data file found - created a new one at {self.path.name}.")
            return

        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict) or not isinstance(data.get("beds"), list) \
                    or not isinstance(data.get("plantings"), list):
                raise ValueError("missing 'beds' or 'plantings' lists")
        except (json.JSONDecodeError, ValueError, UnicodeDecodeError) as exc:
            backup = self._backup_corrupt_file()
            self._write(empty_template())
            self.load_messages.append(
                f"Data file was corrupted ({exc.__class__.__name__}). "
                f"Backed it up to {backup.name} and started with a clean file.")
            return

        for i, raw in enumerate(data["beds"], start=1):
            try:
                bed = Bed.from_dict(raw)
                self.beds[bed.bed_id] = bed
            except (KeyError, TypeError, ValueError) as exc:
                self.load_messages.append(f"Skipped bad bed record #{i}: {exc}")

        for i, raw in enumerate(data["plantings"], start=1):
            try:
                p = Planting.from_dict(raw)
                if p.bed_id not in self.beds:
                    raise ValueError(f"unknown bed '{p.bed_id}'")
                self.plantings[p.planting_id] = p
            except (KeyError, TypeError, ValueError) as exc:
                self.load_messages.append(f"Skipped bad planting record #{i}: {exc}")

    def _backup_corrupt_file(self) -> Path:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = self.path.with_name(f"{self.path.stem}.corrupt-{stamp}.json")
        shutil.copy2(self.path, backup)
        return backup

    # ---- saving ---------------------------------------------------------
    def to_dict(self) -> dict:
        return {
            "schema_version": SCHEMA_VERSION,
            "saved_at": datetime.now().isoformat(timespec="seconds"),
            "beds": [b.to_dict() for b in self.beds.values()],
            "plantings": [p.to_dict() for p in self.plantings.values()],
        }

    def save(self) -> None:
        self._write(self.to_dict())

    def _write(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            os.replace(tmp, self.path)
        except Exception:
            if os.path.exists(tmp):
                os.remove(tmp)
            raise

    # ---- CRUD -----------------------------------------------------------
    def add_bed(self, bed: Bed) -> None:
        self.beds[bed.bed_id] = bed
        self.save()

    def update_bed(self, bed: Bed) -> None:
        self.beds[bed.bed_id] = bed
        self.save()

    def delete_bed(self, bed_id: str) -> int:
        """Delete a bed and its plantings. Returns how many plantings were removed."""
        removed = [pid for pid, p in self.plantings.items() if p.bed_id == bed_id]
        for pid in removed:
            del self.plantings[pid]
        self.beds.pop(bed_id, None)
        self.save()
        return len(removed)

    def add_planting(self, planting: Planting) -> None:
        self.plantings[planting.planting_id] = planting
        self.save()

    def update_planting(self, planting: Planting) -> None:
        self.plantings[planting.planting_id] = planting
        self.save()

    def delete_planting(self, planting_id: str) -> None:
        self.plantings.pop(planting_id, None)
        self.save()

    def next_bed_id(self) -> str:
        return _next_id("B", self.beds.keys())

    def next_planting_id(self) -> str:
        return _next_id("P", self.plantings.keys())


def _next_id(prefix: str, existing) -> str:
    numbers = [int(x[len(prefix):]) for x in existing
               if x.startswith(prefix) and x[len(prefix):].isdigit()]
    return f"{prefix}{(max(numbers) + 1) if numbers else 1:03d}"


# ---- CSV helpers --------------------------------------------------------

def records_to_csv(records: list[dict], fields: list[str]) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(records)
    return buf.getvalue()


def plantings_to_csv(plantings: list[Planting]) -> str:
    return records_to_csv([p.to_dict() for p in plantings], PLANTING_FIELDS)


def beds_to_csv(beds: list[Bed]) -> str:
    return records_to_csv([b.to_dict() for b in beds], BED_FIELDS)
