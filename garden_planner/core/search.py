"""Keyword and category-based filtering of plantings."""

from __future__ import annotations

from datetime import date

from .models import Planting


def search_plantings(
    plantings: list[Planting],
    keyword: str = "",
    categories: list[str] | None = None,
    statuses: list[str] | None = None,
    bed_ids: list[str] | None = None,
    sown_from: date | None = None,
    sown_to: date | None = None,
) -> list[Planting]:
    """Return plantings matching ALL given filters. Empty filters are ignored.

    The keyword is matched (case-insensitive) against plant name, variety,
    notes, gardener, planting ID and bed ID. Multiple words must all match.
    """
    words = [w for w in keyword.lower().split() if w]
    results = []
    for p in plantings:
        haystack = " ".join([p.plant_name, p.variety, p.notes, p.gardener,
                             p.planting_id, p.bed_id, p.category]).lower()
        if words and not all(w in haystack for w in words):
            continue
        if categories and p.category not in categories:
            continue
        if statuses and p.status not in statuses:
            continue
        if bed_ids and p.bed_id not in bed_ids:
            continue
        if sown_from and p.sow_date < sown_from:
            continue
        if sown_to and p.sow_date > sown_to:
            continue
        results.append(p)
    return sorted(results, key=lambda p: (p.sow_date, p.planting_id))
