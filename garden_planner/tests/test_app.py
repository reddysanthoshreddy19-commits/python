"""Smoke tests for the Streamlit UI using Streamlit's AppTest."""

import os
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from core.sample_data import load_sample_into
from core.storage import GardenStore

APP = str(Path(__file__).resolve().parent.parent / "app.py")


@pytest.fixture
def app(tmp_path, monkeypatch):
    path = tmp_path / "ui.json"
    load_sample_into(GardenStore(path))
    monkeypatch.setenv("GARDEN_DATA_FILE", str(path))
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    return at, path


def test_every_page_renders(app):
    at, _ = app
    for page in at.sidebar.radio[0].options:
        at.sidebar.radio[0].set_value(page).run()
        assert not at.exception, f"{page}: {at.exception}"


def test_add_planting_validation_and_save(app):
    at, path = app
    at.sidebar.radio[0].set_value("➕ Add planting").run()
    at.text_input[1].set_value("")       # plant name blank
    at.text_input[3].set_value("abc")    # days to harvest
    at.text_input[4].set_value("0")      # quantity
    at.button[0].click().run()
    errors = " ".join(e.value for e in at.error)
    assert "Plant name is required" in errors and "whole number" in errors and "between 1" in errors

    at.text_input[1].set_value("Pumpkin")
    at.text_input[3].set_value("90")
    at.text_input[4].set_value("3")
    at.button[0].click().run()
    assert not at.exception
    assert any("Pumpkin" in p.plant_name for p in GardenStore(path).plantings.values())
