"""Regenerate the demo dataset in data/ (dates are relative to today).

Run:  python make_sample_data.py
Creates:
  data/garden_data.json              - the app's live data file (8 beds, 46 plantings)
  data/sample_beds.csv               - beds in CSV
  data/sample_plantings.csv          - plantings in CSV
  data/sample_plantings.json         - plantings in JSON
  data/sample_import_with_errors.csv - 10 rows (8 deliberately invalid) for the import demo
"""

import json
from pathlib import Path

from core.sample_data import build_sample, load_sample_into, sample_csv_files
from core.storage import DEFAULT_DATA_FILE, GardenStore

DATA_DIR = Path(__file__).resolve().parent / "data"


def main():
    DATA_DIR.mkdir(exist_ok=True)
    load_sample_into(GardenStore(DEFAULT_DATA_FILE))
    for name, content in sample_csv_files().items():
        (DATA_DIR / name).write_text(content, encoding="utf-8")
    _, plantings = build_sample()
    (DATA_DIR / "sample_plantings.json").write_text(
        json.dumps([p.to_dict() for p in plantings], indent=2), encoding="utf-8")
    print(f"Sample data written to {DATA_DIR}")


if __name__ == "__main__":
    main()
