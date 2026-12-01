"""Mitsubishi Ecodan (air-to-water heat pump) entities.

An Ecodan is connected through the same Wi-Fi adapter and /smart API as an air
conditioner; pymitsubishi detects it from the payload (``controller.is_atw``) and
exposes its state as ``controller.atw_status`` (:class:`pymitsubishi.EcodanStatus`).

Each platform module checks :func:`is_ecodan` during setup and, for a heat pump,
adds the entities defined here instead of the air-conditioner entities.

Write support: pymitsubishi has verified the zone flow setpoint command on real
hardware (FTC6). The power, zone mode, hot water setpoint and boost commands are
derived from the protocol specification and not yet verified, so the entities
that send them are only created when the integration's experimental features
option is enabled.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.components.select import SelectEntity
from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.components.switch import SwitchEntity
from homeassistant.components.water_heater import (
    STATE_ECO,
    STATE_HIGH_DEMAND,
    STATE_PERFORMANCE,
    WaterHeaterEntity,
    WaterHeaterEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    ATTR_TEMPERATURE,
    PERCENTAGE,
    EntityCategory,
    UnitOfEnergy,
    UnitOfFrequency,
    UnitOfPower,
    UnitOfTemperature,
    UnitOfTime,
    UnitOfVolumeFlowRate,
)
from pymitsubishi import EcodanOperationMode, EcodanStatus, ZoneMode

from .const import CONF_EXPERIMENTAL_FEATURES
from .coordinator import MitsubishiDataUpdateCoordinator
from .entity import _NO_OPTIMISTIC, MitsubishiEntity

# Flow setpoint range. Wide enough for cooling (the unit reports e.g. 18 °C) and
# heating; the FTC applies its own limits on top.
ECODAN_MIN_FLOW_TEMP = 5.0
ECODAN_MAX_FLOW_TEMP = 60.0
ECODAN_MIN_DHW_TEMP = 30.0
ECODAN_MAX_DHW_TEMP = 60.0

HEATING_ZONE_MODES = [ZoneMode.HEAT_TARGET, ZoneMode.HEAT_FLOW, ZoneMode.HEAT_COMPENSATION]
COOLING_ZONE_MODES = [ZoneMode.COOL_TARGET, ZoneMode.COOL_FLOW, ZoneMode.COOL_COMPENSATION]


def is_ecodan(coordinator: MitsubishiDataUpdateCoordinator) -> bool:
    """Return True if the connected unit is an Ecodan air-to-water heat pump."""
    return getattr(coordinator.controller, "is_atw", False) is True


def experimental_enabled(config_entry: ConfigEntry) -> bool:
    """Return True if the user enabled experimental features for this entry."""
    return bool(config_entry.options.get(CONF_EXPERIMENTAL_FEATURES, False))


def _has_zone2(coordinator: MitsubishiDataUpdateCoordinator) -> bool:
    return getattr(coordinator.controller, "has_zone2", False) is True


def _has_cooling(coordinator: MitsubishiDataUpdateCoordinator) -> bool:
    status = getattr(coordinator.controller, "atw_status", None)
    return getattr(status, "has_cooling", False) is True


def _enum_name(value: Any) -> str | None:
    """Lower-case enum name; None for None and for raw values the library could not map."""
    name = getattr(value, "name", None)
    return name.lower() if name else None


def _cop(delivered: float | None, consumed: float | None) -> float | None:
    if delivered is None or not consumed:
        return None
    return round(delivered / consumed, 2)


class MitsubishiEcodanEntity(MitsubishiEntity):
    """Base class for Ecodan entities.

    Device info, unique ID and the command helper come from MitsubishiEntity, which
    names the device "Mitsubishi Ecodan" for air-to-water units.
    """

    @property
    def status(self) -> EcodanStatus | None:
        """Return the latest parsed heat pump status."""
        return getattr(self.coordinator.controller, "atw_status", None)

    @property
    def available(self) -> bool:
        """Return True if the last update succeeded and contained heat pump data."""
        return self.coordinator.last_update_success and self.status is not None


# --- Sensors ---------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class EcodanSensorEntityDescription(SensorEntityDescription):
    """Describes an Ecodan sensor."""

    value_fn: Callable[[EcodanStatus], Any]
    zone2: bool = False
    cooling: bool = False


def _temperature(key: str, attr: str, **kwargs: Any) -> EcodanSensorEntityDescription:
    return EcodanSensorEntityDescription(
        key=key,
        translation_key=key,
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda s: getattr(s, attr),
        **kwargs,
    )


def _energy(key: str, attr: str, **kwargs: Any) -> EcodanSensorEntityDescription:
    return EcodanSensorEntityDescription(
        key=key,
        translation_key=key,
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        # The unit reports today's running total, which resets at midnight;
        # TOTAL_INCREASING treats the drop as a new cycle.
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda s: getattr(s, attr),
        **kwargs,
    )


SENSORS: tuple[EcodanSensorEntityDescription, ...] = (
    _temperature("flow_temperature", "flow_temperature"),
    _temperature("return_temperature", "return_temperature"),
    EcodanSensorEntityDescription(
        key="flow_return_difference",
        translation_key="flow_return_difference",
        device_class=SensorDeviceClass.TEMPERATURE_DELTA,
        native_unit_of_measurement=UnitOfTemperature.KELVIN,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda s: s.delta_t,
    ),
    _temperature("outdoor_temperature", "outdoor_temperature"),
    _temperature("zone1_room_temperature", "zone1_room_temperature"),
    _temperature("zone2_room_temperature", "zone2_room_temperature", zone2=True),
    _temperature("hot_water_temperature", "dhw_tank_temperature"),
    _temperature(
        "mixing_tank_temperature",
        "mixing_tank_temperature",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    _temperature(
        "refrigerant_temperature",
        "refrigerant_temperature",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    _temperature(
        "condensing_temperature",
        "condensing_temperature",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    EcodanSensorEntityDescription(
        key="operation_mode",
        translation_key="operation_mode",
        device_class=SensorDeviceClass.ENUM,
        options=[mode.name.lower() for mode in EcodanOperationMode],
        value_fn=lambda s: _enum_name(s.operation_mode),
    ),
    EcodanSensorEntityDescription(
        key="compressor_frequency",
        translation_key="compressor_frequency",
        device_class=SensorDeviceClass.FREQUENCY,
        native_unit_of_measurement=UnitOfFrequency.HERTZ,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda s: s.compressor_frequency,
    ),
    EcodanSensorEntityDescription(
        key="flow_rate",
        translation_key="flow_rate",
        device_class=SensorDeviceClass.VOLUME_FLOW_RATE,
        native_unit_of_measurement=UnitOfVolumeFlowRate.LITERS_PER_MINUTE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda s: s.primary_flow_rate_lmin,
    ),
    EcodanSensorEntityDescription(
        key="input_power",
        translation_key="input_power",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.KILO_WATT,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda s: s.input_power_kw,
    ),
    EcodanSensorEntityDescription(
        key="output_power",
        translation_key="output_power",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.KILO_WATT,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda s: s.output_power_kw,
    ),
    _energy("consumed_energy_heating", "consumed_heating_kwh"),
    _energy("consumed_energy_hot_water", "consumed_dhw_kwh"),
    _energy("consumed_energy_cooling", "consumed_cooling_kwh", cooling=True),
    _energy("delivered_energy_heating", "delivered_heating_kwh"),
    _energy("delivered_energy_hot_water", "delivered_dhw_kwh"),
    _energy("delivered_energy_cooling", "delivered_cooling_kwh", cooling=True),
    EcodanSensorEntityDescription(
        key="cop_heating",
        translation_key="cop_heating",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        value_fn=lambda s: _cop(s.delivered_heating_kwh, s.consumed_heating_kwh),
    ),
    EcodanSensorEntityDescription(
        key="cop_hot_water",
        translation_key="cop_hot_water",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        value_fn=lambda s: _cop(s.delivered_dhw_kwh, s.consumed_dhw_kwh),
    ),
    EcodanSensorEntityDescription(
        key="zone1_demand",
        translation_key="zone1_demand",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda s: s.zone1_demand,
    ),
    EcodanSensorEntityDescription(
        key="zone2_demand",
        translation_key="zone2_demand",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        zone2=True,
        value_fn=lambda s: s.zone2_demand,
    ),
    EcodanSensorEntityDescription(
        key="run_hours",
        translation_key="run_hours",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.HOURS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda s: s.run_hours,
    ),
    EcodanSensorEntityDescription(
        key="controller_version",
        translation_key="controller_version",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda s: getattr(s.ftc_version, "name", s.ftc_version),
    ),
    EcodanSensorEntityDescription(
        key="controller_software",
        translation_key="controller_software",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda s: s.ftc_software or None,
    ),
)


def _included(description: Any, coordinator: MitsubishiDataUpdateCoordinator) -> bool:
    if getattr(description, "zone2", False) and not _has_zone2(coordinator):
        return False
    return not (getattr(description, "cooling", False) and not _has_cooling(coordinator))


class MitsubishiEcodanSensor(MitsubishiEcodanEntity, SensorEntity):
    """Ecodan sensor."""

    entity_description: EcodanSensorEntityDescription

    def __init__(
        self,
        coordinator: MitsubishiDataUpdateCoordinator,
        config_entry: ConfigEntry,
        description: EcodanSensorEntityDescription,
    ) -> None:
        """Initialize the sensor."""
        self.entity_description = description
        super().__init__(coordinator, config_entry, f"ecodan_{description.key}")

    @property
    def native_value(self) -> Any:
        """Return the sensor value."""
        status = self.status
        return None if status is None else self.entity_description.value_fn(status)


def ecodan_sensors(
    coordinator: MitsubishiDataUpdateCoordinator, config_entry: ConfigEntry
) -> list[MitsubishiEcodanSensor]:
    """Create the sensors for a heat pump."""
    return [
        MitsubishiEcodanSensor(coordinator, config_entry, description)
        for description in SENSORS
        if _included(description, coordinator)
    ]


# --- Binary sensors ----------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class EcodanBinarySensorEntityDescription(BinarySensorEntityDescription):
    """Describes an Ecodan binary sensor."""

    value_fn: Callable[[EcodanStatus], bool | None]


def _running(key: str, attr: str, **kwargs: Any) -> EcodanBinarySensorEntityDescription:
    return EcodanBinarySensorEntityDescription(
        key=key,
        translation_key=key,
        device_class=BinarySensorDeviceClass.RUNNING,
        value_fn=lambda s: getattr(s, attr),
        **kwargs,
    )


BINARY_SENSORS: tuple[EcodanBinarySensorEntityDescription, ...] = (
    _running("compressor", "compressor_running"),
    _running("water_pump", "primary_pump"),
    _running("booster_heater", "booster_heater"),
    _running("immersion_heater", "immersion_heater"),
    _running("hot_water_active", "dhw_active"),
    EcodanBinarySensorEntityDescription(
        key="defrost",
        translation_key="defrost",
        value_fn=lambda s: None if s.defrost is None else s.defrost != 0,
    ),
    EcodanBinarySensorEntityDescription(
        key="holiday_mode",
        translation_key="holiday_mode",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda s: s.holiday_mode,
    ),
    EcodanBinarySensorEntityDescription(
        key="hot_water_prohibited",
        translation_key="hot_water_prohibited",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda s: s.prohibit_dhw,
    ),
)


class MitsubishiEcodanBinarySensor(MitsubishiEcodanEntity, BinarySensorEntity):
    """Ecodan binary sensor."""

    entity_description: EcodanBinarySensorEntityDescription

    def __init__(
        self,
        coordinator: MitsubishiDataUpdateCoordinator,
        config_entry: ConfigEntry,
        description: EcodanBinarySensorEntityDescription,
    ) -> None:
        """Initialize the binary sensor."""
        self.entity_description = description
        super().__init__(coordinator, config_entry, f"ecodan_{description.key}")

    @property
    def is_on(self) -> bool | None:
        """Return the sensor state."""
        status = self.status
        return None if status is None else self.entity_description.value_fn(status)


def ecodan_binary_sensors(
    coordinator: MitsubishiDataUpdateCoordinator, config_entry: ConfigEntry
) -> list[MitsubishiEcodanBinarySensor]:
    """Create the binary sensors for a heat pump."""
    return [MitsubishiEcodanBinarySensor(coordinator, config_entry, d) for d in BINARY_SENSORS]


# --- Zone flow setpoint (number) ----------------------------------------------------


class MitsubishiEcodanFlowSetpoint(MitsubishiEcodanEntity, NumberEntity):
    """Water flow setpoint of a heating/cooling zone.

    The unit uses this value when the zone is in a flow-temperature control mode.
    """

    _attr_device_class = NumberDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_native_min_value = ECODAN_MIN_FLOW_TEMP
    _attr_native_max_value = ECODAN_MAX_FLOW_TEMP
    _attr_native_step = 0.5
    _attr_mode = NumberMode.BOX

    def __init__(
        self,
        coordinator: MitsubishiDataUpdateCoordinator,
        config_entry: ConfigEntry,
        zone: int,
    ) -> None:
        """Initialize the setpoint for one zone."""
        self._zone = zone
        self._attr_translation_key = f"zone{zone}_flow_setpoint"
        super().__init__(coordinator, config_entry, f"ecodan_zone{zone}_flow_setpoint")

    @property
    def native_value(self) -> float | None:
        """Return the current setpoint."""
        optimistic = self._optimistic_value("native_value")
        if optimistic is not _NO_OPTIMISTIC:
            return float(optimistic)
        status = self.status
        return None if status is None else getattr(status, f"zone{self._zone}_flow_setpoint")

    async def async_set_native_value(self, value: float) -> None:
        """Set the setpoint, keeping the other zone's setpoint unchanged."""
        status = self.status
        if status is None:
            return
        zone1 = value if self._zone == 1 else status.zone1_flow_setpoint
        zone2 = value if self._zone == 2 else status.zone2_flow_setpoint
        # A single-zone system has no zone 2 setpoint; reuse zone 1's value.
        zone1 = value if zone1 is None else zone1
        zone2 = zone1 if zone2 is None else zone2
        self._set_optimistic(native_value=value)
        await self._execute_command_with_refresh(
            f"set zone {self._zone} flow setpoint to {value} °C",
            self.coordinator.controller.set_zone_flow_setpoint,
            zone1,
            zone2,
        )


def ecodan_numbers(
    coordinator: MitsubishiDataUpdateCoordinator, config_entry: ConfigEntry
) -> list[MitsubishiEcodanFlowSetpoint]:
    """Create the zone flow setpoints for a heat pump."""
    entities = [MitsubishiEcodanFlowSetpoint(coordinator, config_entry, 1)]
    if _has_zone2(coordinator):
        entities.append(MitsubishiEcodanFlowSetpoint(coordinator, config_entry, 2))
    return entities


# --- Zone control mode (select, experimental) -----------------------------------------


class MitsubishiEcodanZoneMode(MitsubishiEcodanEntity, SelectEntity):
    """Control mode of a zone: room target, flow temperature or compensation curve."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self,
        coordinator: MitsubishiDataUpdateCoordinator,
        config_entry: ConfigEntry,
        zone: int,
    ) -> None:
        """Initialize the zone mode select."""
        self._zone = zone
        self._attr_translation_key = f"zone{zone}_mode"
        modes = HEATING_ZONE_MODES + (COOLING_ZONE_MODES if _has_cooling(coordinator) else [])
        self._attr_options = [mode.name.lower() for mode in modes]
        super().__init__(coordinator, config_entry, f"ecodan_zone{zone}_mode")

    @property
    def current_option(self) -> str | None:
        """Return the zone's current mode."""
        status = self.status
        if status is None:
            return None
        option = _enum_name(getattr(status, f"zone{self._zone}_mode"))
        return option if option in self.options else None

    async def async_select_option(self, option: str) -> None:
        """Change this zone's mode, keeping the other zone's mode unchanged."""
        status = self.status
        if status is None:
            return
        mode = ZoneMode[option.upper()]
        zone1 = (
            mode
            if self._zone == 1
            else (status.zone1_mode if status.zone1_mode is not None else mode)
        )
        zone2 = (
            mode
            if self._zone == 2
            else (status.zone2_mode if status.zone2_mode is not None else zone1)
        )
        await self._execute_command_with_refresh(
            f"set zone {self._zone} mode to {option}",
            self.coordinator.controller.set_zone_mode,
            zone1,
            zone2,
        )


def ecodan_selects(
    coordinator: MitsubishiDataUpdateCoordinator, config_entry: ConfigEntry
) -> list[MitsubishiEcodanZoneMode]:
    """Create the zone mode selects (experimental features only)."""
    if not experimental_enabled(config_entry):
        return []
    entities = [MitsubishiEcodanZoneMode(coordinator, config_entry, 1)]
    if _has_zone2(coordinator):
        entities.append(MitsubishiEcodanZoneMode(coordinator, config_entry, 2))
    return entities


# --- Power and hot water boost (switch, experimental) ----------------------------------


class MitsubishiEcodanPowerSwitch(MitsubishiEcodanEntity, SwitchEntity):
    """Turns the heat pump system on or off."""

    _attr_translation_key = "system_power"

    def __init__(
        self, coordinator: MitsubishiDataUpdateCoordinator, config_entry: ConfigEntry
    ) -> None:
        """Initialize the power switch."""
        super().__init__(coordinator, config_entry, "ecodan_system_power")

    @property
    def is_on(self) -> bool | None:
        """Return True if the system is on."""
        status = self.status
        return None if status is None else status.power_on

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the system on."""
        await self._execute_command_with_refresh(
            "turn heat pump on", self.coordinator.controller.set_power, True
        )

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the system off."""
        await self._execute_command_with_refresh(
            "turn heat pump off", self.coordinator.controller.set_power, False
        )


class MitsubishiEcodanBoostSwitch(MitsubishiEcodanEntity, SwitchEntity):
    """Forces hot water production (boost)."""

    _attr_translation_key = "hot_water_boost"

    def __init__(
        self, coordinator: MitsubishiDataUpdateCoordinator, config_entry: ConfigEntry
    ) -> None:
        """Initialize the boost switch."""
        super().__init__(coordinator, config_entry, "ecodan_hot_water_boost")

    @property
    def is_on(self) -> bool | None:
        """Return True while hot water production is forced."""
        status = self.status
        return None if status is None else status.forced_dhw

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Start the boost."""
        await self._execute_command_with_refresh(
            "start hot water boost", self.coordinator.controller.set_dhw_boost, True
        )

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Stop the boost."""
        await self._execute_command_with_refresh(
            "stop hot water boost", self.coordinator.controller.set_dhw_boost, False
        )


def ecodan_switches(
    coordinator: MitsubishiDataUpdateCoordinator, config_entry: ConfigEntry
) -> list[SwitchEntity]:
    """Create the power and boost switches (experimental features only)."""
    if not experimental_enabled(config_entry):
        return []
    return [
        MitsubishiEcodanPowerSwitch(coordinator, config_entry),
        MitsubishiEcodanBoostSwitch(coordinator, config_entry),
    ]


# --- Hot water tank (water heater) ---------------------------------------------------


class MitsubishiEcodanWaterHeater(MitsubishiEcodanEntity, WaterHeaterEntity):
    """Domestic hot water tank.

    Shows the tank temperature, setpoint and mode. Changing the setpoint is only
    offered with experimental features enabled.
    """

    _attr_translation_key = "hot_water"
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_min_temp = ECODAN_MIN_DHW_TEMP
    _attr_max_temp = ECODAN_MAX_DHW_TEMP
    _attr_target_temperature_step = 0.5

    def __init__(
        self, coordinator: MitsubishiDataUpdateCoordinator, config_entry: ConfigEntry
    ) -> None:
        """Initialize the water heater."""
        super().__init__(coordinator, config_entry, "ecodan_hot_water")
        self._attr_supported_features = (
            WaterHeaterEntityFeature.TARGET_TEMPERATURE
            if experimental_enabled(config_entry)
            else WaterHeaterEntityFeature(0)
        )

    @property
    def current_temperature(self) -> float | None:
        """Return the tank temperature."""
        status = self.status
        return None if status is None else status.dhw_tank_temperature

    @property
    def target_temperature(self) -> float | None:
        """Return the hot water setpoint."""
        status = self.status
        return None if status is None else status.dhw_setpoint

    @property
    def current_operation(self) -> str | None:
        """Return high demand while boosting, otherwise eco or performance."""
        status = self.status
        if status is None:
            return None
        if status.forced_dhw:
            return STATE_HIGH_DEMAND
        if status.dhw_eco is None:
            return None
        return STATE_ECO if status.dhw_eco else STATE_PERFORMANCE

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Set the hot water setpoint."""
        if (temperature := kwargs.get(ATTR_TEMPERATURE)) is None:
            return
        await self._execute_command_with_refresh(
            f"set hot water setpoint to {temperature} °C",
            self.coordinator.controller.set_dhw_setpoint,
            float(temperature),
        )
