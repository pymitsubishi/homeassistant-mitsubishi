"""Tests for Ecodan (air-to-water heat pump) support."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.components.water_heater import (
    STATE_ECO,
    STATE_HIGH_DEMAND,
    STATE_PERFORMANCE,
    WaterHeaterEntityFeature,
)
from pymitsubishi import EcodanOperationMode, EcodanStatus, ZoneMode, parse_atw_code_values
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.mitsubishi import (
    binary_sensor,
    climate,
    number,
    select,
    sensor,
    switch,
    water_heater,
)
from custom_components.mitsubishi.const import (
    CONF_EXPERIMENTAL_FEATURES,
    CONF_OPTIMISTIC_UPDATES,
    DOMAIN,
)
from custom_components.mitsubishi.ecodan import (
    BINARY_SENSORS,
    SENSORS,
    MitsubishiEcodanBinarySensor,
    MitsubishiEcodanBoostSwitch,
    MitsubishiEcodanFlowSetpoint,
    MitsubishiEcodanPowerSwitch,
    MitsubishiEcodanSensor,
    MitsubishiEcodanWaterHeater,
    MitsubishiEcodanZoneMode,
    ecodan_sensors,
    is_ecodan,
)
from custom_components.mitsubishi.switch import MitsubishiCloudConnectionSwitch

COMPONENT = Path(__file__).parent.parent / "custom_components" / "mitsubishi"

# Real captured packets from an FTC6 + PUZ-WM112 (taken from pymitsubishi's tests).
CAPTURED_CODES = [
    "fc62027a100907d007d007080708177032965000009e",  # 0x09 setpoints
    "fc62027a100b0a280a28f0c40b09c40b7e000000008e",  # 0x0B room/outdoor temperatures
    "fc62027a100c079e700802731162a909c40b00000080",  # 0x0C flow/return/tank
    "fc62027a10260000000001040413880708070800002a",  # 0x26 operation
]
CAPTURED_PROFILE = "fc7b027a10c903000100140300010100000000000013"


def _status(**overrides) -> EcodanStatus:
    values = {
        "power_on": True,
        "operation_mode": EcodanOperationMode.HEATING,
        "zone1_mode": ZoneMode.HEAT_FLOW,
        "zone2_mode": ZoneMode.HEAT_COMPENSATION,
        "dhw_eco": True,
        "forced_dhw": False,
        "flow_temperature": 35.5,
        "return_temperature": 30.0,
        "delta_t": 5.5,
        "outdoor_temperature": 4.0,
        "zone1_room_temperature": 21.0,
        "zone2_room_temperature": 19.5,
        "dhw_tank_temperature": 48.0,
        "zone1_flow_setpoint": 35.0,
        "zone2_flow_setpoint": 30.0,
        "dhw_setpoint": 50.0,
        "compressor_frequency": 42,
        "compressor_running": True,
        "primary_pump": True,
        "booster_heater": False,
        "immersion_heater": False,
        "dhw_active": False,
        "defrost": 0,
        "holiday_mode": False,
        "prohibit_dhw": False,
        "primary_flow_rate_lmin": 18,
        "run_hours": 4321,
        "input_power_kw": 1,
        "output_power_kw": 4,
        "consumed_heating_kwh": 6.0,
        "delivered_heating_kwh": 21.0,
        "consumed_dhw_kwh": 2.0,
        "delivered_dhw_kwh": 5.0,
        "consumed_cooling_kwh": 0.0,
        "delivered_cooling_kwh": 0.0,
        "has_cooling": False,
    }
    values.update(overrides)
    return EcodanStatus(**values)


@pytest.fixture
def ecodan_coordinator(mock_coordinator):
    """A coordinator whose controller reports an Ecodan with two zones."""
    mock_coordinator.controller.is_atw = True
    mock_coordinator.controller.has_zone2 = True
    mock_coordinator.controller.atw_status = _status()
    mock_coordinator.last_update_success = True
    return mock_coordinator


@pytest.fixture
def experimental_entry():
    return MockConfigEntry(
        domain=DOMAIN,
        title="Test Mitsubishi Ecodan",
        unique_id="00:11:22:33:44:55",
        data={"host": "192.168.1.100"},
        options={CONF_EXPERIMENTAL_FEATURES: True},
        entry_id="test_entry_id",
    )


async def _setup(hass, module, coordinator, entry):
    hass.data[DOMAIN] = {entry.entry_id: coordinator}
    add = MagicMock()
    await module.async_setup_entry(hass, entry, add)
    return add.call_args[0][0] if add.call_args else None


# --- detection and platform setup ------------------------------------------------------


def test_is_ecodan_requires_a_real_true(mock_coordinator):
    assert not is_ecodan(mock_coordinator)  # MagicMock attribute is not True
    mock_coordinator.controller.is_atw = True
    assert is_ecodan(mock_coordinator)


@pytest.mark.asyncio
async def test_climate_adds_nothing_for_ecodan(hass, ecodan_coordinator, mock_config_entry):
    assert await _setup(hass, climate, ecodan_coordinator, mock_config_entry) is None


@pytest.mark.asyncio
async def test_sensor_platform_adds_ecodan_sensors(hass, ecodan_coordinator, mock_config_entry):
    entities = await _setup(hass, sensor, ecodan_coordinator, mock_config_entry)
    assert entities and all(isinstance(e, MitsubishiEcodanSensor) for e in entities)
    keys = {e.entity_description.key for e in entities}
    assert {"flow_temperature", "zone2_room_temperature", "cop_heating"} <= keys
    assert "consumed_energy_cooling" not in keys  # unit without cooling


@pytest.mark.asyncio
async def test_binary_sensor_platform_adds_ecodan_sensors(
    hass, ecodan_coordinator, mock_config_entry
):
    entities = await _setup(hass, binary_sensor, ecodan_coordinator, mock_config_entry)
    assert len(entities) == len(BINARY_SENSORS)
    assert all(isinstance(e, MitsubishiEcodanBinarySensor) for e in entities)


@pytest.mark.asyncio
async def test_number_platform_adds_one_setpoint_per_zone(
    hass, ecodan_coordinator, mock_config_entry
):
    entities = await _setup(hass, number, ecodan_coordinator, mock_config_entry)
    assert [e.unique_id.rsplit("_", 3)[-3] for e in entities] == ["zone1", "zone2"]


@pytest.mark.asyncio
async def test_single_zone_unit(hass, ecodan_coordinator, mock_config_entry):
    ecodan_coordinator.controller.has_zone2 = False
    numbers = await _setup(hass, number, ecodan_coordinator, mock_config_entry)
    assert len(numbers) == 1
    keys = {d.description.key for d in SENSORS} - {
        e.entity_description.key for e in ecodan_sensors(ecodan_coordinator, mock_config_entry)
    }
    assert {"zone2_room_temperature", "zone2_demand"} <= keys


@pytest.mark.asyncio
async def test_untested_controls_need_experimental_features(
    hass, ecodan_coordinator, mock_config_entry
):
    assert await _setup(hass, select, ecodan_coordinator, mock_config_entry) == []
    switches = await _setup(hass, switch, ecodan_coordinator, mock_config_entry)
    assert [type(e) for e in switches] == [MitsubishiCloudConnectionSwitch]
    heaters = await _setup(hass, water_heater, ecodan_coordinator, mock_config_entry)
    assert heaters[0].supported_features == WaterHeaterEntityFeature(0)


@pytest.mark.asyncio
async def test_experimental_features_add_controls(hass, ecodan_coordinator, experimental_entry):
    selects = await _setup(hass, select, ecodan_coordinator, experimental_entry)
    assert len(selects) == 2 and all(isinstance(e, MitsubishiEcodanZoneMode) for e in selects)
    switches = await _setup(hass, switch, ecodan_coordinator, experimental_entry)
    assert {type(e) for e in switches} == {
        MitsubishiCloudConnectionSwitch,
        MitsubishiEcodanPowerSwitch,
        MitsubishiEcodanBoostSwitch,
    }
    heaters = await _setup(hass, water_heater, ecodan_coordinator, experimental_entry)
    assert heaters[0].supported_features == WaterHeaterEntityFeature.TARGET_TEMPERATURE


@pytest.mark.asyncio
async def test_water_heater_not_added_for_air_conditioner(
    hass, mock_coordinator, mock_config_entry
):
    assert await _setup(hass, water_heater, mock_coordinator, mock_config_entry) is None


# --- entity behaviour ------------------------------------------------------------------


def test_device_is_named_ecodan(ecodan_coordinator, mock_config_entry):
    entity = MitsubishiEcodanSensor(ecodan_coordinator, mock_config_entry, SENSORS[0])
    assert entity.device_info["name"] == "Mitsubishi Ecodan 33:44:55"
    assert entity.unique_id.endswith("_ecodan_flow_temperature")


def _sensor(coordinator, entry, key):
    description = next(d for d in SENSORS if d.description.key == key)
    return MitsubishiEcodanSensor(coordinator, entry, description)


@pytest.mark.parametrize(
    ("key", "expected"),
    [
        ("flow_temperature", 35.5),
        ("flow_return_difference", 5.5),
        ("hot_water_temperature", 48.0),
        ("operation_mode", "heating"),
        ("compressor_frequency", 42),
        ("flow_rate", 18),
        ("consumed_energy_heating", 6.0),
        ("delivered_energy_hot_water", 5.0),
        ("cop_heating", 3.5),
        ("cop_hot_water", 2.5),
        ("run_hours", 4321),
    ],
)
def test_sensor_values(ecodan_coordinator, mock_config_entry, key, expected):
    assert _sensor(ecodan_coordinator, mock_config_entry, key).native_value == expected


def test_cop_is_unknown_without_consumption(ecodan_coordinator, mock_config_entry):
    ecodan_coordinator.controller.atw_status = _status(consumed_heating_kwh=0.0)
    assert _sensor(ecodan_coordinator, mock_config_entry, "cop_heating").native_value is None


def test_unavailable_without_status(ecodan_coordinator, mock_config_entry):
    entity = _sensor(ecodan_coordinator, mock_config_entry, "flow_temperature")
    ecodan_coordinator.controller.atw_status = None
    assert not entity.available
    assert entity.native_value is None


@pytest.mark.parametrize(("defrost", "expected"), [(0, False), (2, True), (None, None)])
def test_defrost(ecodan_coordinator, mock_config_entry, defrost, expected):
    ecodan_coordinator.controller.atw_status = _status(defrost=defrost)
    sensor = next(d for d in BINARY_SENSORS if d.description.key == "defrost")
    assert (
        MitsubishiEcodanBinarySensor(ecodan_coordinator, mock_config_entry, sensor).is_on
        is expected
    )


def test_binary_sensor_values(ecodan_coordinator, mock_config_entry):
    states = {
        d.description.key: MitsubishiEcodanBinarySensor(
            ecodan_coordinator, mock_config_entry, d
        ).is_on
        for d in BINARY_SENSORS
    }
    assert states["compressor"] is True
    assert states["booster_heater"] is False


@pytest.mark.asyncio
async def test_flow_setpoint_keeps_other_zone(hass, ecodan_coordinator, mock_config_entry):
    entity = MitsubishiEcodanFlowSetpoint(ecodan_coordinator, mock_config_entry, 2)
    assert entity.native_value == 30.0
    with patch.object(entity, "_execute_command_with_refresh", AsyncMock()) as execute:
        await entity.async_set_native_value(32.5)
    execute.assert_called_once()
    assert execute.call_args.args[1:] == (
        ecodan_coordinator.controller.set_zone_flow_setpoint,
        35.0,
        32.5,
    )


@pytest.mark.asyncio
async def test_flow_setpoint_single_zone(hass, ecodan_coordinator, mock_config_entry):
    ecodan_coordinator.controller.atw_status = _status(zone2_flow_setpoint=None)
    entity = MitsubishiEcodanFlowSetpoint(ecodan_coordinator, mock_config_entry, 1)
    with patch.object(entity, "_execute_command_with_refresh", AsyncMock()) as execute:
        await entity.async_set_native_value(40.0)
    assert execute.call_args.args[2:] == (40.0, 40.0)


@pytest.mark.asyncio
async def test_flow_setpoint_optimistic(hass, ecodan_coordinator):
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={"host": "192.168.1.100"},
        options={CONF_OPTIMISTIC_UPDATES: True},
        entry_id="e",
    )
    entity = MitsubishiEcodanFlowSetpoint(ecodan_coordinator, entry, 1)
    entity.hass = hass
    entity.async_write_ha_state = MagicMock()
    with patch.object(entity, "_execute_command_with_refresh", AsyncMock()):
        await entity.async_set_native_value(41.0)
    assert entity.native_value == 41.0


@pytest.mark.asyncio
async def test_flow_setpoint_without_status_does_nothing(
    hass, ecodan_coordinator, mock_config_entry
):
    entity = MitsubishiEcodanFlowSetpoint(ecodan_coordinator, mock_config_entry, 1)
    ecodan_coordinator.controller.atw_status = None
    with patch.object(entity, "_execute_command_with_refresh", AsyncMock()) as execute:
        await entity.async_set_native_value(40.0)
    execute.assert_not_called()
    assert entity.native_value is None


def test_zone_mode_options(ecodan_coordinator, experimental_entry):
    entity = MitsubishiEcodanZoneMode(ecodan_coordinator, experimental_entry, 1)
    assert entity.options == ["heat_target", "heat_flow", "heat_compensation"]
    assert entity.current_option == "heat_flow"
    ecodan_coordinator.controller.atw_status = _status(
        has_cooling=True, zone1_mode=ZoneMode.COOL_FLOW
    )
    cooling = MitsubishiEcodanZoneMode(ecodan_coordinator, experimental_entry, 1)
    assert "cool_flow" in cooling.options
    assert cooling.current_option == "cool_flow"


def test_zone_mode_outside_options_is_unknown(ecodan_coordinator, experimental_entry):
    entity = MitsubishiEcodanZoneMode(ecodan_coordinator, experimental_entry, 1)
    ecodan_coordinator.controller.atw_status = _status(zone1_mode=ZoneMode.DRY_UP)
    assert entity.current_option is None
    ecodan_coordinator.controller.atw_status = None
    assert entity.current_option is None


@pytest.mark.asyncio
async def test_zone_mode_keeps_other_zone(hass, ecodan_coordinator, experimental_entry):
    entity = MitsubishiEcodanZoneMode(ecodan_coordinator, experimental_entry, 1)
    with patch.object(entity, "_execute_command_with_refresh", AsyncMock()) as execute:
        await entity.async_select_option("heat_compensation")
    assert execute.call_args.args[1:] == (
        ecodan_coordinator.controller.set_zone_mode,
        ZoneMode.HEAT_COMPENSATION,
        ZoneMode.HEAT_COMPENSATION,
    )
    entity2 = MitsubishiEcodanZoneMode(ecodan_coordinator, experimental_entry, 2)
    with patch.object(entity2, "_execute_command_with_refresh", AsyncMock()) as execute:
        await entity2.async_select_option("heat_target")
    assert execute.call_args.args[2:] == (ZoneMode.HEAT_FLOW, ZoneMode.HEAT_TARGET)
    ecodan_coordinator.controller.atw_status = None
    with patch.object(entity, "_execute_command_with_refresh", AsyncMock()) as execute:
        await entity.async_select_option("heat_flow")
    execute.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("cls", "method", "attr"),
    [
        (MitsubishiEcodanPowerSwitch, "set_power", "power_on"),
        (MitsubishiEcodanBoostSwitch, "set_dhw_boost", "forced_dhw"),
    ],
)
async def test_switches(hass, ecodan_coordinator, experimental_entry, cls, method, attr):
    entity = cls(ecodan_coordinator, experimental_entry)
    assert entity.is_on is getattr(ecodan_coordinator.controller.atw_status, attr)
    with patch.object(entity, "_execute_command_with_refresh", AsyncMock()) as execute:
        await entity.async_turn_on()
        await entity.async_turn_off()
    controller_method = getattr(ecodan_coordinator.controller, method)
    assert [c.args[1:] for c in execute.call_args_list] == [
        (controller_method, True),
        (controller_method, False),
    ]
    ecodan_coordinator.controller.atw_status = None
    assert entity.is_on is None


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({}, STATE_ECO),
        ({"dhw_eco": False}, STATE_PERFORMANCE),
        ({"forced_dhw": True}, STATE_HIGH_DEMAND),
        ({"dhw_eco": None}, None),
    ],
)
def test_water_heater_operation(ecodan_coordinator, mock_config_entry, overrides, expected):
    ecodan_coordinator.controller.atw_status = _status(**overrides)
    entity = MitsubishiEcodanWaterHeater(ecodan_coordinator, mock_config_entry)
    assert entity.current_operation == expected


@pytest.mark.asyncio
async def test_water_heater(hass, ecodan_coordinator, experimental_entry):
    entity = MitsubishiEcodanWaterHeater(ecodan_coordinator, experimental_entry)
    assert entity.current_temperature == 48.0
    assert entity.target_temperature == 50.0
    with patch.object(entity, "_execute_command_with_refresh", AsyncMock()) as execute:
        await entity.async_set_temperature(temperature=52)
        await entity.async_set_temperature()
    execute.assert_called_once()
    assert execute.call_args.args[1:] == (ecodan_coordinator.controller.set_dhw_setpoint, 52.0)
    ecodan_coordinator.controller.atw_status = None
    assert entity.current_temperature is None
    assert entity.target_temperature is None
    assert entity.current_operation is None


# --- real captured data and translations --------------------------------------------------


def test_captured_ftc6_packets(ecodan_coordinator, mock_config_entry):
    """Feed real packets through the library and check the entities read them."""
    ecodan_coordinator.controller.atw_status = parse_atw_code_values(
        CAPTURED_CODES, CAPTURED_PROFILE
    )
    values = {
        e.entity_description.key: e.native_value
        for e in ecodan_sensors(ecodan_coordinator, mock_config_entry)
    }
    assert values["flow_temperature"] == 19.5
    assert values["return_temperature"] == 20.5
    assert values["flow_return_difference"] == -1.0
    assert values["outdoor_temperature"] == 23.0
    assert values["hot_water_temperature"] == 44.5
    assert values["operation_mode"] == "off"
    assert values["controller_version"] == "FTC6"
    assert (
        MitsubishiEcodanFlowSetpoint(ecodan_coordinator, mock_config_entry, 1).native_value == 18.0
    )


def _entity_keys() -> dict[str, set[str]]:
    keys: dict[str, set[str]] = {
        "sensor": {d.description.translation_key for d in SENSORS},
        "binary_sensor": {d.description.translation_key for d in BINARY_SENSORS},
        "number": {"zone1_flow_setpoint", "zone2_flow_setpoint"},
        "select": {"zone1_mode", "zone2_mode"},
        "switch": {"system_power", "hot_water_boost"},
        "water_heater": {"hot_water"},
    }
    return keys


@pytest.mark.parametrize("filename", ["strings.json", "translations/en.json"])
def test_every_entity_is_translated(filename):
    strings = json.loads((COMPONENT / filename).read_text())["entity"]
    for platform, keys in _entity_keys().items():
        missing = {k for k in keys if not strings.get(platform, {}).get(k, {}).get("name")}
        assert not missing, (platform, missing)
    operation_states = set(strings["sensor"]["operation_mode"]["state"])
    assert operation_states == {m.name.lower() for m in EcodanOperationMode}
    zone_states = set(strings["select"]["zone1_mode"]["state"])
    assert zone_states == {m.name.lower() for m in ZoneMode}


# --- end-to-end setup with the real library controller -----------------------------------


def _adapter_response() -> str:
    """Decrypted /smart response as the adapter sends it for an Ecodan."""
    codes = "".join(f"<VALUE>{code}</VALUE>" for code in CAPTURED_CODES)
    return (
        "<LSV><MAC>00:11:22:33:44:55</MAC><SERIAL>ECODAN0001</SERIAL>"
        f"<CODE>{codes}</CODE>"
        f"<PROFILECODE><DATA><VALUE>{CAPTURED_PROFILE}</VALUE></DATA></PROFILECODE></LSV>"
    )


@pytest.mark.asyncio
async def test_full_setup_with_captured_ecodan(hass):
    """Set up the integration against captured FTC6 data and check the resulting states."""
    from homeassistant.helpers import device_registry as dr
    from homeassistant.helpers import entity_registry as er

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Mitsubishi Ecodan (00:11:22:33:44:55)",
        unique_id="00:11:22:33:44:55",
        data={"host": "192.168.1.100"},
        entry_id="ecodan_entry",
    )
    entry.add_to_hass(hass)

    with (
        patch("pymitsubishi.MitsubishiAPI.send_status_request", return_value=_adapter_response()),
        patch("pymitsubishi.MitsubishiAPI.get_unit_info", return_value={}),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    entities = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    by_key = {e.unique_id.removeprefix("00:11:22:33:44:55_"): e for e in entities}

    assert not any(e.domain == "climate" for e in entities)
    assert "ecodan_hot_water" in by_key and by_key["ecodan_hot_water"].domain == "water_heater"

    flow = hass.states.get(by_key["ecodan_flow_temperature"].entity_id)
    assert flow.state == "19.5"
    assert flow.name == "Mitsubishi Ecodan 33:44:55 Flow temperature"
    assert hass.states.get(by_key["ecodan_operation_mode"].entity_id).state == "off"
    assert hass.states.get(by_key["ecodan_zone1_flow_setpoint"].entity_id).state == "18.0"

    tank = hass.states.get(by_key["ecodan_hot_water"].entity_id)
    assert tank.attributes["current_temperature"] == 44.5
    assert tank.attributes["temperature"] == 50.0

    device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, "00:11:22:33:44:55")})
    assert device.name == "Mitsubishi Ecodan 33:44:55"
