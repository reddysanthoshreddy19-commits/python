"""Data models for the Community Garden Planner.

Two record types:
    Bed       - a physical garden bed / plot
    Planting  - one crop sown in a bed (plant, sow date, harvest info)
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date

# ---- Allowed values (domain constraints) ---------------------------------

CATEGORIES = ["Vegetable", "Herb", "Fruit", "Flower", "Legume", "Leafy Green"]
STATUSES = ["Planned", "Sown", "Growing", "Harvested", "Failed"]
SUNLIGHT_LEVELS = ["Full Sun", "Partial Shade", "Full Shade"]
SOIL_TYPES = ["Loam", "Clay", "Sandy", "Silt", "Compost Mix"]

# Statuses where the crop is still in the ground
ACTIVE_STATUSES = ["Sown", "Growing"]

DATE_FORMAT = "%Y-%m-%d"

# Validation limits
MAX_BED_SIZE_SQM = 500.0
MAX_DAYS_TO_HARVEST = 365
MAX_QUANTITY = 10_000
MAX_YIELD_KG = 5_000.0
MAX_NOTES_LENGTH = 500


@dataclass
class Bed:
    bed_id: str
    name: str
    location: str
    size_sqm: float
    sunlight: str
    soil_type: str
    notes: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Bed":
        return cls(
            bed_id=str(d["bed_id"]),
            name=str(d["name"]),
            location=str(d.get("location", "")),
            size_sqm=float(d["size_sqm"]),
            sunlight=str(d["sunlight"]),
            soil_type=str(d["soil_type"]),
            notes=str(d.get("notes", "") or ""),
        )


@dataclass
class Planting:
    planting_id: str
    bed_id: str
    plant_name: str
    category: str
    variety: str
    sow_date: date
    days_to_harvest: int
    quantity: int
    status: str
    harvest_date: date | None = None
    yield_kg: float = 0.0
    notes: str = ""
    gardener: str = ""
    created_on: date = field(default_factory=date.today)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["sow_date"] = self.sow_date.strftime(DATE_FORMAT)
        d["harvest_date"] = self.harvest_date.strftime(DATE_FORMAT) if self.harvest_date else ""
        d["created_on"] = self.created_on.strftime(DATE_FORMAT)
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Planting":
        from datetime import datetime

        def parse(value):
            if value in (None, ""):
                return None
            if isinstance(value, date):
                return value
            return datetime.strptime(str(value), DATE_FORMAT).date()

        return cls(
            planting_id=str(d["planting_id"]),
            bed_id=str(d["bed_id"]),
            plant_name=str(d["plant_name"]),
            category=str(d["category"]),
            variety=str(d.get("variety", "") or ""),
            sow_date=parse(d["sow_date"]),
            days_to_harvest=int(d["days_to_harvest"]),
            quantity=int(d["quantity"]),
            status=str(d["status"]),
            harvest_date=parse(d.get("harvest_date")),
            yield_kg=float(d.get("yield_kg") or 0.0),
            notes=str(d.get("notes", "") or ""),
            gardener=str(d.get("gardener", "") or ""),
            created_on=parse(d.get("created_on")) or date.today(),
        )
