"""Water heater platform for the Mitsubishi integration (Ecodan hot water tank)."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .ecodan import MitsubishiEcodanWaterHeater, is_ecodan


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the hot water tank of an Ecodan heat pump."""
    coordinator = hass.data[DOMAIN][config_entry.entry_id]
    if is_ecodan(coordinator):
        async_add_entities([MitsubishiEcodanWaterHeater(coordinator, config_entry)])
