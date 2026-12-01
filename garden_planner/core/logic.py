"""Core business logic: harvest timing, crop health status, bed usage, warnings."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from .models import ACTIVE_STATUSES, Bed, Planting

DUE_SOON_DAYS = 7               # harvest within a week -> "Due soon"
MAX_PLANTS_PER_SQM = 25         # above this a bed is flagged as overcrowded
LATE_HARVEST_GRACE_DAYS = 14    # overdue by more than this -> critical


def expected_harvest_date(p: Planting) -> date:
    return p.sow_date + timedelta(days=p.days_to_harvest)


def days_until_harvest(p: Planting, today: date | None = None) -> int:
    today = today or date.today()
    return (expected_harvest_date(p) - today).days


def growth_progress(p: Planting, today: date | None = None) -> float:
    """Fraction 0..1 of the growing period completed."""
    today = today or date.today()
    if p.status == "Harvested":
        return 1.0
    if p.status in ("Planned", "Failed") or today < p.sow_date:
        return 0.0
    elapsed = (today - p.sow_date).days
    return max(0.0, min(1.0, elapsed / p.days_to_harvest))


def timing_label(p: Planting, today: date | None = None) -> str:
    """Human-friendly timing indicator used in tables and warnings."""
    today = today or date.today()
    if p.status == "Harvested":
        actual = (p.harvest_date - p.sow_date).days if p.harvest_date else None
        if actual is None:
            return "Harvested"
        diff = actual - p.days_to_harvest
        if diff > 0:
            return f"Harvested ({diff}d late)"
        if diff < 0:
            return f"Harvested ({-diff}d early)"
        return "Harvested (on time)"
    if p.status == "Failed":
        return "Failed"
    if p.status == "Planned":
        if p.sow_date < today:
            return f"Sowing overdue ({(today - p.sow_date).days}d)"
        return f"Sow in {(p.sow_date - today).days}d"
    left = days_until_harvest(p, today)
    if left < 0:
        return f"Overdue ({-left}d)"
    if left <= DUE_SOON_DAYS:
        return f"Due soon ({left}d)"
    return f"On track ({left}d left)"


def health_flag(p: Planting, today: date | None = None) -> str:
    """One-word indicator: OK / DUE / OVERDUE / CRITICAL / DONE / FAILED / PLANNED."""
    today = today or date.today()
    if p.status == "Harvested":
        return "DONE"
    if p.status == "Failed":
        return "FAILED"
    if p.status == "Planned":
        return "OVERDUE" if p.sow_date < today else "PLANNED"
    left = days_until_harvest(p, today)
    if left < -LATE_HARVEST_GRACE_DAYS:
        return "CRITICAL"
    if left < 0:
        return "OVERDUE"
    if left <= DUE_SOON_DAYS:
        return "DUE"
    return "OK"


@dataclass
class BedUsage:
    bed: Bed
    active_plantings: int
    active_plants: int
    density: float          # active plants per m²
    total_yield_kg: float
    yield_per_sqm: float

    @property
    def overcrowded(self) -> bool:
        return self.density > MAX_PLANTS_PER_SQM


def bed_usage(bed: Bed, plantings: list[Planting]) -> BedUsage:
    mine = [p for p in plantings if p.bed_id == bed.bed_id]
    active = [p for p in mine if p.status in ACTIVE_STATUSES]
    plants = sum(p.quantity for p in active)
    total_yield = sum(p.yield_kg for p in mine if p.status == "Harvested")
    return BedUsage(
        bed=bed,
        active_plantings=len(active),
        active_plants=plants,
        density=round(plants / bed.size_sqm, 1) if bed.size_sqm else 0.0,
        total_yield_kg=round(total_yield, 2),
        yield_per_sqm=round(total_yield / bed.size_sqm, 2) if bed.size_sqm else 0.0,
    )


@dataclass
class Warning:
    level: str      # "critical" | "warning" | "info"
    record_id: str
    message: str


def find_warnings(beds: list[Bed], plantings: list[Planting], today: date | None = None) -> list[Warning]:
    """Threshold checks: overdue harvests, missed sowing, overcrowding, odd entries."""
    today = today or date.today()
    out: list[Warning] = []

    for p in plantings:
        flag = health_flag(p, today)
        label = f"{p.plant_name} in {p.bed_id}"
        if flag == "CRITICAL":
            out.append(Warning("critical", p.planting_id,
                               f"{label} is {-days_until_harvest(p, today)} days past expected harvest."))
        elif flag == "OVERDUE" and p.status in ACTIVE_STATUSES:
            out.append(Warning("warning", p.planting_id,
                               f"{label} is ready - harvest overdue by {-days_until_harvest(p, today)} days."))
        elif flag == "OVERDUE" and p.status == "Planned":
            out.append(Warning("warning", p.planting_id,
                               f"{label} was planned for {p.sow_date} but not sown yet."))
        elif flag == "DUE":
            out.append(Warning("info", p.planting_id,
                               f"{label} due for harvest in {days_until_harvest(p, today)} days."))

        if p.status == "Harvested" and p.yield_kg == 0 and p.category != "Flower":
            out.append(Warning("warning", p.planting_id, f"{label} marked Harvested but yield is 0 kg."))
        if p.status == "Harvested" and p.harvest_date:
            actual = (p.harvest_date - p.sow_date).days
            if actual < p.days_to_harvest * 0.5:
                out.append(Warning("info", p.planting_id,
                                   f"{label} harvested after only {actual} days "
                                   f"(expected {p.days_to_harvest}) - check the entry."))

    for bed in beds:
        usage = bed_usage(bed, plantings)
        if usage.overcrowded:
            out.append(Warning("warning", bed.bed_id,
                               f"Bed {bed.bed_id} ({bed.name}) is overcrowded: {usage.density} plants/m² "
                               f"(limit {MAX_PLANTS_PER_SQM})."))
        if usage.active_plantings == 0:
            out.append(Warning("info", bed.bed_id, f"Bed {bed.bed_id} ({bed.name}) is empty - free to plant."))

    order = {"critical": 0, "warning": 1, "info": 2}
    return sorted(out, key=lambda w: order[w.level])
