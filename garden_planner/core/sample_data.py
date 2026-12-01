"""Realistic demo dataset (8 beds, 42 plantings) built relative to today's
date, so the demo always shows a mix of on-track, due-soon, overdue and
harvested crops. Also produces a CSV with deliberately broken rows to
demonstrate the bulk importer's error log."""

from __future__ import annotations

import random
from datetime import date, timedelta

from .models import Bed, Planting
from .storage import GardenStore, beds_to_csv, plantings_to_csv

BEDS = [
    Bed("B001", "Sunny Corner", "North Plot", 12.0, "Full Sun", "Loam", "Best bed for tomatoes"),
    Bed("B002", "Herb Spiral", "Entrance", 4.5, "Full Sun", "Sandy", "Raised stone spiral"),
    Bed("B003", "Shade Patch", "Under Neem Tree", 8.0, "Partial Shade", "Clay", ""),
    Bed("B004", "Raised Bed A", "South Plot", 6.0, "Full Sun", "Compost Mix", "Kids' club bed"),
    Bed("B005", "Raised Bed B", "South Plot", 6.0, "Full Sun", "Compost Mix", ""),
    Bed("B006", "Flower Border", "Fence Line", 10.0, "Partial Shade", "Loam", "Pollinator strip"),
    Bed("B007", "Legume Row", "East Plot", 15.0, "Full Sun", "Silt", "Rotation: legumes this season"),
    Bed("B008", "Small Pot Bed", "Terrace", 1.0, "Full Shade", "Compost Mix", "Tiny trial bed"),
]

# (plant, category, typical days to harvest, typical yield kg per plant, bed choices)
CROPS = [
    ("Tomato", "Vegetable", 75, 2.5, ["B001", "B004"]),
    ("Brinjal", "Vegetable", 80, 1.8, ["B001", "B005"]),
    ("Okra", "Vegetable", 55, 0.6, ["B005", "B001"]),
    ("Chilli", "Vegetable", 90, 0.4, ["B001", "B004"]),
    ("Carrot", "Vegetable", 70, 0.08, ["B004", "B005"]),
    ("Radish", "Vegetable", 30, 0.1, ["B003", "B005"]),
    ("Spinach", "Leafy Green", 40, 0.15, ["B003"]),
    ("Fenugreek (Methi)", "Leafy Green", 30, 0.05, ["B003", "B008"]),
    ("Lettuce", "Leafy Green", 45, 0.25, ["B003"]),
    ("Coriander", "Herb", 40, 0.03, ["B002", "B008"]),
    ("Basil", "Herb", 60, 0.1, ["B002"]),
    ("Mint", "Herb", 90, 0.2, ["B002", "B008"]),
    ("Curry Leaf", "Herb", 180, 0.3, ["B002"]),
    ("Strawberry", "Fruit", 100, 0.3, ["B004"]),
    ("Watermelon", "Fruit", 85, 4.0, ["B007"]),
    ("Papaya", "Fruit", 270, 15.0, ["B007"]),
    ("Marigold", "Flower", 60, 0.0, ["B006"]),
    ("Sunflower", "Flower", 80, 0.2, ["B006"]),
    ("Zinnia", "Flower", 65, 0.0, ["B006"]),
    ("Green Beans", "Legume", 55, 0.3, ["B007"]),
    ("Peas", "Legume", 65, 0.2, ["B007"]),
    ("Cowpea", "Legume", 70, 0.25, ["B007"]),
]

GARDENERS = ["Anita", "Ravi", "Meera", "Kiran", "Sameer", "Lakshmi", "Joseph", ""]
VARIETIES = ["Local", "Hybrid", "Heirloom", "Organic", ""]


def build_sample(today: date | None = None, seed: int = 42) -> tuple[list[Bed], list[Planting]]:
    today = today or date.today()
    rng = random.Random(seed)
    plantings: list[Planting] = []

    for i in range(1, 43):
        name, cat, days, kg_per_plant, beds = CROPS[(i - 1) % len(CROPS)]
        bed_id = rng.choice(beds)
        qty = rng.randint(2, 20) if cat != "Herb" else rng.randint(1, 8)
        variety = rng.choice(VARIETIES)
        gardener = rng.choice(GARDENERS)

        # Spread sowing dates over the last ~10 months, plus some planned ones
        scenario = rng.random()
        if scenario < 0.10:                               # planned, future
            sow = today + timedelta(days=rng.randint(3, 40))
            status = "Planned"
        elif scenario < 0.14:                             # planned but missed
            sow = today - timedelta(days=rng.randint(3, 15))
            status = "Planned"
        else:
            sow = today - timedelta(days=rng.randint(5, 300))
            elapsed = (today - sow).days
            if elapsed >= days:
                status = rng.choices(["Harvested", "Growing", "Failed"], [0.78, 0.12, 0.10])[0]
                if status == "Growing":  # a little past due -> realistic "overdue" crop
                    sow = today - timedelta(days=days + rng.randint(2, 25))
            else:
                status = "Sown" if elapsed < days * 0.2 else "Growing"

        harvest_date, yield_kg, notes = None, 0.0, ""
        if status == "Harvested":
            offset = rng.randint(-8, 15)
            harvest_date = min(today, sow + timedelta(days=max(1, days + offset)))
            yield_kg = round(qty * kg_per_plant * rng.uniform(0.6, 1.3), 2)
            notes = rng.choice(["Good harvest", "Some pest damage on leaves", "Shared with volunteers",
                                "Sold at weekend market", "Excellent quality", ""])
        elif status == "Failed":
            notes = rng.choice(["Aphid infestation", "Waterlogging after heavy rain",
                                "Seeds did not germinate", "Eaten by birds"])
        elif status in ("Sown", "Growing"):
            notes = rng.choice(["Watering daily", "Added compost", "Staked plants",
                                "Neem oil spray applied", ""])

        plantings.append(Planting(
            planting_id=f"P{i:03d}", bed_id=bed_id, plant_name=name, category=cat, variety=variety,
            sow_date=sow, days_to_harvest=days, quantity=qty, status=status,
            harvest_date=harvest_date, yield_kg=yield_kg, notes=notes, gardener=gardener,
            created_on=min(today, sow),
        ))

    # Boundary / edge cases that are still VALID
    plantings += [
        Planting("P043", "B008", "Microgreens", "Leafy Green", "Mixed", today - timedelta(days=1), 1, 1,
                 "Sown", notes="Boundary: minimum days-to-harvest (1)", gardener="Meera"),
        Planting("P044", "B008", "Coriander", "Herb", "Local", today - timedelta(days=20), 40, 40,
                 "Growing", notes="Edge: crowded tiny bed (40 plants on 1 m²)", gardener="Ravi"),
        Planting("P045", "B007", "Mango Sapling", "Fruit", "Banganapalli", today - timedelta(days=30), 365, 1,
                 "Growing", notes="Boundary: maximum days-to-harvest (365)", gardener="Joseph"),
        Planting("P046", "B001", "Tomato", "Vegetable", "Cherry", today - timedelta(days=100), 75, 6,
                 "Harvested", harvest_date=today - timedelta(days=70), yield_kg=0.0,
                 notes="Edge: harvested but yield not recorded", gardener="Anita"),
    ]
    return list(BEDS), plantings


def broken_rows_csv(today: date | None = None) -> str:
    """Planting rows with deliberate errors for the import demo."""
    today = today or date.today()
    t = today.isoformat()
    future = (today + timedelta(days=10)).isoformat()
    header = ("planting_id,bed_id,plant_name,category,variety,sow_date,days_to_harvest,quantity,"
              "status,harvest_date,yield_kg,notes,gardener")
    rows = [
        f"X001,B001,Pumpkin,Vegetable,Local,{(today - timedelta(days=20)).isoformat()},90,3,Growing,,0,Valid row,Ravi",
        "X002,B099,Cabbage,Vegetable,,2026-02-30,60,5,Growing,,0,Bad bed + impossible date,",
        f"X003,B002,Thyme,Spice,,{t},60,5,Sown,,0,Unknown category,",
        f"X004,B003,Spinach,Leafy Green,,{t},abc,5,Sown,,0,Days not a number,",
        f"X005,B004,Carrot,Vegetable,,{t},70,-4,Sown,,0,Negative quantity,",
        f"X006,B005,Beetroot,Vegetable,,{future},60,5,Growing,,0,Growing but sow date in future,",
        f"X007,B001,Tomato,Vegetable,,{(today - timedelta(days=90)).isoformat()},75,4,Harvested,,8,Harvested without date,",
        f"X008,B006,,Flower,,{t},60,5,Sown,,0,Missing plant name,",
        f"X009,B007,Peas,Legume,,{(today - timedelta(days=10)).isoformat()},65,10,Growing,,3.5,Yield on unharvested crop,",
        f"X010,B002,Lemongrass,herb,,{(today - timedelta(days=15)).isoformat()},100,2,growing,,,Lower-case values are auto-fixed,Meera",
    ]
    return header + "\n" + "\n".join(rows) + "\n"


def load_sample_into(store: GardenStore, today: date | None = None) -> None:
    beds, plantings = build_sample(today)
    store.beds = {b.bed_id: b for b in beds}
    store.plantings = {p.planting_id: p for p in plantings}
    store.save()


def sample_csv_files(today: date | None = None) -> dict[str, str]:
    beds, plantings = build_sample(today)
    return {
        "sample_beds.csv": beds_to_csv(beds),
        "sample_plantings.csv": plantings_to_csv(plantings),
        "sample_import_with_errors.csv": broken_rows_csv(today),
    }
