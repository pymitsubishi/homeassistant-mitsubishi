"""Tests for the two-character fault code sensor."""

import json
from pathlib import Path
from types import SimpleNamespace

import pymitsubishi
import pytest
from homeassistant.components.sensor import SensorDeviceClass

from custom_components.mitsubishi.faults import (
    FAULT_CODES,
    FAULT_OK,
    FAULT_OPTIONS,
    FAULT_UNKNOWN,
    fault_state,
)
from custom_components.mitsubishi.sensor import MitsubishiFaultCodeSensor

COMPONENT = Path(__file__).parent.parent / "custom_components" / "mitsubishi"


def _errors(error_code=0x8000, short_code=None):
    """ErrorStates-like object; works with and without short_code support in pymitsubishi."""
    abnormal = error_code != 0x8000 or short_code is not None
    return SimpleNamespace(error_code=error_code, short_code=short_code, is_abnormal_state=abnormal)


@pytest.mark.parametrize(
    ("errors", "expected"),
    [
        (None, None),
        (_errors(), FAULT_OK),
        (_errors(0x6840, "E6"), "e6"),
        (_errors(0x8000, "P8"), "p8"),
        (_errors(0x8000, "u4"), "u4"),
        (_errors(0x1102, None), FAULT_UNKNOWN),
        (_errors(0x8000, "ZZ"), FAULT_UNKNOWN),
        (SimpleNamespace(error_code=0x1102, is_abnormal_state=True), FAULT_UNKNOWN),
    ],
)
def test_fault_state(errors, expected):
    assert fault_state(errors) == expected


def test_fault_state_with_default_error_states():
    assert fault_state(pymitsubishi.ErrorStates()) == FAULT_OK


def test_options_cover_all_codes():
    assert FAULT_OPTIONS[0] == FAULT_OK
    assert FAULT_OPTIONS[-1] == FAULT_UNKNOWN
    assert len(FAULT_OPTIONS) == len(set(FAULT_OPTIONS)) == len(FAULT_CODES) + 2
    assert all(option == option.lower() for option in FAULT_OPTIONS)


@pytest.mark.parametrize("filename", ["strings.json", "translations/en.json"])
def test_every_option_is_translated(filename):
    strings = json.loads((COMPONENT / filename).read_text())
    fault = strings["entity"]["sensor"]["fault_code"]
    assert fault["name"]
    assert set(fault["state"]) == set(FAULT_OPTIONS)


def test_sensor_ok(mock_coordinator, mock_config_entry):
    mock_coordinator.data.errors = _errors()
    sensor = MitsubishiFaultCodeSensor(mock_coordinator, mock_config_entry)

    assert sensor.device_class == SensorDeviceClass.ENUM
    assert sensor.options == FAULT_OPTIONS
    assert sensor.translation_key == "fault_code"
    assert sensor.unique_id.endswith("_fault_code")
    assert sensor.native_value == FAULT_OK
    assert sensor.extra_state_attributes == {
        "short_code": None,
        "error_code": "8000",
        "description": None,
    }


def test_sensor_fault(mock_coordinator, mock_config_entry):
    mock_coordinator.data.errors = _errors(0x6840, "E6")
    sensor = MitsubishiFaultCodeSensor(mock_coordinator, mock_config_entry)

    assert sensor.native_value == "e6"
    assert sensor.extra_state_attributes == {
        "short_code": "E6",
        "error_code": "6840",
        "description": FAULT_CODES["E6"],
    }


def test_sensor_without_error_data(mock_coordinator, mock_config_entry):
    sensor = MitsubishiFaultCodeSensor(mock_coordinator, mock_config_entry)
    mock_coordinator.data = None

    assert sensor.native_value is None
    assert sensor.extra_state_attributes is None
