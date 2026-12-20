"""The Mitsubishi Air Conditioner integration."""

from __future__ import annotations

import logging

import requests.exceptions
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pymitsubishi import MitsubishiAPI, MitsubishiController

from .const import (
    CONF_ADMIN_PASSWORD,
    CONF_ADMIN_USERNAME,
    CONF_ENCRYPTION_KEY,
    CONF_SCAN_INTERVAL,
    DEFAULT_ADMIN_PASSWORD,
    DEFAULT_ADMIN_USERNAME,
    DEFAULT_ENCRYPTION_KEY,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)
from .coordinator import MitsubishiDataUpdateCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [
    Platform.CLIMATE,
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.SELECT,
    Platform.NUMBER,
    Platform.SWITCH,
]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Mitsubishi Air Conditioner from a config entry."""

    host = entry.data[CONF_HOST]
    encryption_key = entry.data.get(CONF_ENCRYPTION_KEY, DEFAULT_ENCRYPTION_KEY)
    admin_username = entry.data.get(CONF_ADMIN_USERNAME, DEFAULT_ADMIN_USERNAME)
    admin_password = entry.data.get(CONF_ADMIN_PASSWORD, DEFAULT_ADMIN_PASSWORD)
    scan_interval = entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)

    try:
        # Initialize the API and controller with admin credentials
        api = MitsubishiAPI(
            device_host_port=host,
            encryption_key=encryption_key,
            admin_username=admin_username,
            admin_password=admin_password,
        )
        controller = MitsubishiController(api=api)

        # Test connection and raise ConfigEntryNotReady if it fails
        try:
            await hass.async_add_executor_job(controller.fetch_status)
        except Exception as e:
            raise ConfigEntryNotReady(f"Unable to connect to Mitsubishi AC at {host}") from e

        # Create data update coordinator with custom scan interval
        coordinator = MitsubishiDataUpdateCoordinator(hass, controller, entry, scan_interval)

        # Fetch unit info for device registry enrichment
        try:
            unit_info = await coordinator.get_unit_info()
        except requests.exceptions.HTTPError:
            unit_info = {}

        # Fetch initial data
        await coordinator.async_config_entry_first_refresh()

        # Get device information from coordinator data and unit info.
        # Prefer coordinator.data.mac: it comes from the unauthenticated status
        # poll that always succeeds, and it's what entity.py uses for every
        # entity's own device_info. unit_info's MAC comes from the authenticated
        # /unitinfo page, which silently returns {} on a 401 (wrong admin creds -
        # the auth on these adapters isn't a fixed vendor default) - using that
        # MAC here, with a bare `host` fallback, let this registration disagree
        # with every entity's, producing two devices for one physical unit.
        device_mac = getattr(coordinator.data, "mac", None) or unit_info.get(
            "Adaptor Information", {}
        ).get("MAC address")
        device_serial = unit_info.get("Adaptor Information", {}).get("ID")
        device_model = unit_info.get("Adaptor Information", {}).get("Adaptor name")

        sw_versions = []
        if (ver := unit_info.get("Adaptor Information", {}).get("Application version")) is not None:
            sw_versions.append(f"App: {ver}")
        if (ver := unit_info.get("Adaptor Information", {}).get("Release version")) is not None:
            sw_versions.append(f"Rel: {ver}")
        if (ver := unit_info.get("Adaptor Information", {}).get("Flash version")) is not None:
            sw_versions.append(f"Flash: {ver}")
        if (ver := unit_info.get("Adaptor Information", {}).get("Boot version")) is not None:
            sw_versions.append(f"Boot: {ver}")
        if (
            ver := unit_info.get("Adaptor Information", {}).get("Common platform version")
        ) is not None:
            sw_versions.append(f"CP: {ver}")
        if (
            ver := unit_info.get("Adaptor Information", {}).get("Test release version")
        ) is not None:
            sw_versions.append(f"Test: {ver}")
        sw_version_str = " | ".join(sw_versions)

        # Register device in device registry with comprehensive info
        device_registry = dr.async_get(hass)
        device_registry.async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={(DOMAIN, device_mac or host)},
            manufacturer="Mitsubishi Electric",
            model=device_model,
            name=f"Mitsubishi AC {device_mac[-8:]}" if device_mac else f"Mitsubishi AC ({host})",
            sw_version=sw_version_str,
            serial_number=device_serial,
            suggested_area="Living Room",
            configuration_url=f"http://{host}",
        )

        # Store coordinator in hass data
        hass.data.setdefault(DOMAIN, {})
        hass.data[DOMAIN][entry.entry_id] = coordinator

        # Forward the setup to platforms
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

        return True

    except Exception as ex:
        _LOGGER.exception("[%s] Failed to set up Mitsubishi Air Conditioner: %s", entry.title, ex)
        raise ConfigEntryNotReady from ex


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""

    # Unload platforms
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

    if unload_ok:
        # Clean up coordinator
        coordinator = hass.data[DOMAIN].pop(entry.entry_id)

        # If remote temperature mode was enabled, tell the AC to use internal sensor
        # This prevents the AC from being stuck with stale remote temperature data
        if coordinator.remote_temp_mode:
            try:
                _LOGGER.info(
                    "[%s] Switching AC to internal temperature sensor during unload", entry.title
                )
                await hass.async_add_executor_job(
                    coordinator.controller.set_current_temperature, None
                )
            except Exception:
                _LOGGER.warning(
                    "[%s] Failed to switch AC to internal sensor during unload, "
                    "AC may continue using last remote temperature",
                    entry.title,
                )

        # Close API connection
        await hass.async_add_executor_job(coordinator.controller.api.close)

    return unload_ok

async def async_remove_config_entry_device(
    hass: HomeAssistant, config_entry: ConfigEntry, device_entry: dr.DeviceEntry
) -> bool:
    """Allow removal of an orphaned IP-based device only."""
    host = config_entry.data[CONF_HOST]

    if device_entry.config_entries != {config_entry.entry_id}:
        return False

    if device_entry.identifiers != {(DOMAIN, host)}:
        return False

    registry = er.async_get(hass)

    if er.async_entries_for_device(
        registry, device_entry.id, include_disabled_entities=True
    ):
        return False

    return any(
        other.id != device_entry.id
        and any(
            domain == DOMAIN and identifier != host
            for domain, identifier in other.identifiers
        )
        and er.async_entries_for_device(
            registry, other.id, include_disabled_entities=True
        )
        for other in dr.async_entries_for_config_entry(
            dr.async_get(hass), config_entry.entry_id
        )
    )

async def async_migrate_entry(hass: HomeAssistant, config_entry: ConfigEntry):
    """Migrate old entry."""
    _LOGGER.debug(
        "[%s] Migrating configuration from version %s.%s",
        config_entry.title,
        config_entry.version,
    )

    if config_entry.version > 1:
        # downgrade not supported
        return False

    if config_entry.version == 1:
        return True

    # new_data = {**config_entry.data}
    # hass.config_entries.async_update_entry(
    #     config_entry, data=new_data, version=1, minor_version=1
    # )

    return False
