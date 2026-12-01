"""Defensive input validation.

Every field validator returns a tuple: (clean_value, error_message).
If error_message is None the value is valid.

`validate_bed` and `validate_planting` check a whole raw record (e.g. from a
form, the terminal or a CSV row) and return (record_or_None, [errors]).
The same functions are used by the Streamlit UI, the CLI and the CSV importer,
so the rules are identical everywhere.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from .models import (
    CATEGORIES,
    DATE_FORMAT,
    MAX_BED_SIZE_SQM,
    MAX_DAYS_TO_HARVEST,
    MAX_NOTES_LENGTH,
    MAX_QUANTITY,
    MAX_YIELD_KG,
    SOIL_TYPES,
    STATUSES,
    SUNLIGHT_LEVELS,
    Bed,
    Planting,
)

NAME_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9 '\-()]{1,39}$")
ID_PATTERN = re.compile(r"^[A-Za-z0-9\-_]{1,20}$")
EARLIEST_DATE = date(2000, 1, 1)


# ---- Generic field validators -------------------------------------------

def clean_text(value) -> str:
    """Strip whitespace and collapse internal runs of spaces."""
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def validate_name(value, field_name: str = "Name"):
    text = clean_text(value)
    if not text:
        return None, f"{field_name} is required."
    if not NAME_PATTERN.match(text):
        return None, (f"{field_name} must be 2-40 characters, start with a letter, "
                      "and use only letters, numbers, spaces, - ' ( ).")
    return text, None


def validate_id(value, field_name: str = "ID"):
    text = clean_text(value)
    if not text:
        return None, f"{field_name} is required."
    if not ID_PATTERN.match(text):
        return None, f"{field_name} may only contain letters, numbers, - and _ (max 20)."
    return text.upper(), None


def validate_choice(value, choices: list[str], field_name: str):
    text = clean_text(value)
    if not text:
        return None, f"{field_name} is required."
    for choice in choices:  # case-insensitive match, return canonical spelling
        if choice.lower() == text.lower():
            return choice, None
    return None, f"{field_name} '{text}' is not valid. Choose one of: {', '.join(choices)}."


def validate_int(value, field_name: str, minimum: int, maximum: int):
    text = clean_text(value)
    if text == "":
        return None, f"{field_name} is required."
    try:
        number = float(text)
    except (TypeError, ValueError):
        return None, f"{field_name} must be a whole number (got '{text}')."
    if number != number or number in (float("inf"), float("-inf")) or number != int(number):
        return None, f"{field_name} must be a whole number (got '{text}')."
    number = int(number)
    if not minimum <= number <= maximum:
        return None, f"{field_name} must be between {minimum} and {maximum} (got {number})."
    return number, None


def validate_float(value, field_name: str, minimum: float, maximum: float, required: bool = True):
    text = clean_text(value)
    if text == "":
        if required:
            return None, f"{field_name} is required."
        return 0.0, None
    try:
        number = float(text)
    except (TypeError, ValueError):
        return None, f"{field_name} must be a number (got '{text}')."
    if number != number or number in (float("inf"), float("-inf")):  # NaN / inf
        return None, f"{field_name} must be a real number."
    if not minimum <= number <= maximum:
        return None, f"{field_name} must be between {minimum} and {maximum} (got {number})."
    return round(number, 2), None


def validate_date(value, field_name: str, required: bool = True, today: date | None = None,
                  allow_future_days: int = 0):
    """Parse a YYYY-MM-DD date and check it is within a sensible range."""
    today = today or date.today()
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        parsed = value
    else:
        text = clean_text(value)
        if text == "":
            if required:
                return None, f"{field_name} is required."
            return None, None
        try:
            parsed = datetime.strptime(text, DATE_FORMAT).date()
        except ValueError:
            return None, f"{field_name} must be a real date in YYYY-MM-DD format (got '{text}')."
    if parsed < EARLIEST_DATE:
        return None, f"{field_name} cannot be before {EARLIEST_DATE.isoformat()}."
    latest = today + timedelta(days=allow_future_days)
    if parsed > latest:
        if allow_future_days == 0:
            return None, f"{field_name} cannot be in the future ({parsed.isoformat()})."
        return None, f"{field_name} cannot be more than {allow_future_days} days ahead."
    return parsed, None


def validate_notes(value):
    text = clean_text(value)
    if len(text) > MAX_NOTES_LENGTH:
        return None, f"Notes must be {MAX_NOTES_LENGTH} characters or fewer (got {len(text)})."
    return text, None


# ---- Whole-record validators --------------------------------------------

def validate_bed(raw: dict, existing_ids: set[str] | None = None):
    """Validate a raw bed dict. Returns (Bed | None, [errors])."""
    errors: list[str] = []
    existing_ids = existing_ids or set()

    bed_id, err = validate_id(raw.get("bed_id"), "Bed ID")
    if err:
        errors.append(err)
    elif bed_id in existing_ids:
        errors.append(f"Bed ID '{bed_id}' already exists.")

    name, err = validate_name(raw.get("name"), "Bed name")
    errors += [err] if err else []
    location = clean_text(raw.get("location")) or "Unassigned"
    size, err = validate_float(raw.get("size_sqm"), "Bed size (m²)", 0.1, MAX_BED_SIZE_SQM)
    errors += [err] if err else []
    sunlight, err = validate_choice(raw.get("sunlight"), SUNLIGHT_LEVELS, "Sunlight")
    errors += [err] if err else []
    soil, err = validate_choice(raw.get("soil_type"), SOIL_TYPES, "Soil type")
    errors += [err] if err else []
    notes, err = validate_notes(raw.get("notes"))
    errors += [err] if err else []

    if errors:
        return None, errors
    return Bed(bed_id, name, location, size, sunlight, soil, notes), []


def validate_planting(raw: dict, bed_ids: set[str], existing_ids: set[str] | None = None,
                      today: date | None = None):
    """Validate a raw planting dict. Returns (Planting | None, [errors]).

    Cross-field rules:
      * bed must exist
      * Planned crops may have a sow date up to 365 days ahead; others must be sown already
      * Harvested crops need a harvest date >= sow date (and not in future)
      * Only Harvested crops may have a harvest date or a yield > 0
    """
    today = today or date.today()
    errors: list[str] = []
    existing_ids = existing_ids or set()

    pid, err = validate_id(raw.get("planting_id"), "Planting ID")
    if err:
        errors.append(err)
    elif pid in existing_ids:
        errors.append(f"Planting ID '{pid}' already exists.")

    bed_id, err = validate_id(raw.get("bed_id"), "Bed ID")
    if err:
        errors.append(err)
    elif bed_id not in bed_ids:
        errors.append(f"Bed '{bed_id}' does not exist. Add the bed first.")

    plant_name, err = validate_name(raw.get("plant_name"), "Plant name")
    errors += [err] if err else []
    category, err = validate_choice(raw.get("category"), CATEGORIES, "Category")
    errors += [err] if err else []
    variety = clean_text(raw.get("variety"))[:40]
    status, err = validate_choice(raw.get("status"), STATUSES, "Status")
    errors += [err] if err else []

    future_allowed = 365 if status == "Planned" else 0
    sow_date, err = validate_date(raw.get("sow_date"), "Sow date", today=today,
                                  allow_future_days=future_allowed)
    errors += [err] if err else []

    days, err = validate_int(raw.get("days_to_harvest"), "Days to harvest", 1, MAX_DAYS_TO_HARVEST)
    errors += [err] if err else []
    qty, err = validate_int(raw.get("quantity"), "Quantity", 1, MAX_QUANTITY)
    errors += [err] if err else []

    harvest_date, err = validate_date(raw.get("harvest_date"), "Harvest date", required=False,
                                      today=today)
    errors += [err] if err else []
    yield_kg, err = validate_float(raw.get("yield_kg"), "Yield (kg)", 0, MAX_YIELD_KG, required=False)
    errors += [err] if err else []
    notes, err = validate_notes(raw.get("notes"))
    errors += [err] if err else []
    gardener = clean_text(raw.get("gardener"))[:40]

    # Cross-field checks (only when the individual fields are valid)
    if status == "Harvested":
        if harvest_date is None and not any("Harvest date" in e for e in errors):
            errors.append("Harvest date is required when status is Harvested.")
        if harvest_date and sow_date and harvest_date < sow_date:
            errors.append("Harvest date cannot be before the sow date.")
    elif status:
        if harvest_date is not None:
            errors.append(f"Harvest date should be empty unless status is Harvested (status is {status}).")
        if yield_kg:
            errors.append(f"Yield must be 0 unless status is Harvested (status is {status}).")

    if errors:
        return None, errors
    return Planting(pid, bed_id, plant_name, category, variety, sow_date, days, qty, status,
                    harvest_date, yield_kg or 0.0, notes, gardener), []
