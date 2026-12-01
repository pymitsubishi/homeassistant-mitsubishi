"""Two-character fault codes reported by Mitsubishi indoor units.

The adapter reports the same two-character code that the unit shows on the wired
remote / blinks on the indoor unit (e.g. ``E6``). The descriptions below are short
English summaries; the user-facing text lives in the translation files under
``entity.sensor.fault_code.state``. Exact meanings vary by model; the
installation manual of the unit is authoritative.
"""

from __future__ import annotations

from typing import Any

FAULT_OK = "ok"
FAULT_UNKNOWN = "unknown"

FAULT_CODES: dict[str, str] = {
    # Communication
    "A2": "Communication error",
    "A3": "Communication error",
    "A6": "Communication error",
    "A7": "Communication error (no acknowledgement)",
    "A8": "Communication error (no response)",
    "E0": "Remote controller communication error",
    "E1": "Remote controller communication error",
    "E2": "Remote controller communication error",
    "E3": "Remote controller communication error",
    "E4": "Remote controller communication error",
    "E5": "Remote controller communication error",
    "E6": "Indoor/outdoor unit communication error",
    "E7": "Indoor/outdoor unit communication error",
    "E8": "Indoor/outdoor unit communication error",
    "E9": "Indoor/outdoor unit communication error",
    "EA": "Indoor/outdoor unit communication error",
    "EB": "Indoor/outdoor unit communication error",
    "EC": "Start-up failure",
    "ED": "Circuit board communication error",
    "EF": "Communication error",
    # Outdoor unit protection devices
    "F1": "Reverse phase detected",
    "F2": "Phase L3 open",
    "F3": "Low pressure switch (63L) open",
    "F4": "Thermal protector (49C) open",
    "F5": "High pressure switch (63H) open",
    "F6": "Second high pressure switch (63H2) open",
    "F7": "Outdoor unit control board fault",
    "F8": "Outdoor unit control board fault",
    "F9": "Low and high pressure switches (63L, 63H) open",
    "FA": "CM connector open",
    # Indoor unit
    "P1": "Indoor intake air thermistor (TH1) fault",
    "P2": "Indoor pipe thermistor (TH2) fault",
    "P4": "Drain sensor fault",
    "P5": "Drain pump / condensate fault",
    "P6": "Freeze or overheat protection",
    "P8": "Pipe temperature fault (insufficient cooling/heating)",
    "P9": "Indoor two-phase pipe thermistor (TH5) fault",
    # Outdoor unit
    "U1": "High pressure protection",
    "U2": "Discharge temperature fault (low refrigerant or TH4)",
    "U3": "Outdoor discharge thermistor (TH4) open or shorted",
    "U4": "Outdoor thermistor open or shorted",
    "U5": "Inverter heatsink overheat",
    "U6": "Compressor overcurrent",
    "U7": "Low discharge superheat",
    "U8": "Outdoor fan motor fault",
    "U9": "Supply voltage abnormal",
    "UF": "Compressor overcurrent (compressor locked)",
    "UH": "Outdoor current sensor fault",
    "UL": "Low pressure (63L) protection",
    "UP": "Compressor overcurrent",
}

FAULT_OPTIONS: list[str] = [FAULT_OK, *(code.lower() for code in FAULT_CODES), FAULT_UNKNOWN]


def fault_state(errors: Any) -> str | None:
    """Map a pymitsubishi ErrorStates object to a fault_code sensor state."""
    if errors is None:
        return None
    if not errors.is_abnormal_state:
        return FAULT_OK
    # short_code is available from pymitsubishi releases that decode byte 11.
    code = getattr(errors, "short_code", None)
    if code and code.upper() in FAULT_CODES:
        return str(code).lower()
    return FAULT_UNKNOWN
