"""Config flow for Mitsubishi Air Conditioner integration."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import AbortFlow, section
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import selector
from pymitsubishi import MitsubishiAPI, MitsubishiController

from .const import (
    CONF_ADMIN_PASSWORD,
    CONF_ADMIN_USERNAME,
    CONF_ENCRYPTION_KEY,
    CONF_EXPERIMENTAL_FEATURES,
    CONF_EXTERNAL_TEMP_ENTITY,
    CONF_OPTIMISTIC_UPDATES,
    CONF_REMOTE_TEMP_MODE,
    CONF_SCAN_INTERVAL,
    DEFAULT_ADMIN_PASSWORD,
    DEFAULT_ADMIN_USERNAME,
    DEFAULT_ENCRYPTION_KEY,
    DEFAULT_OPTIMISTIC_UPDATES,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)


def _get_experimental_schema(suggested_value: str | None = None) -> vol.Schema:
    """Get the schema for experimental features configuration."""
    entity_selector = selector.EntitySelector(
        selector.EntitySelectorConfig(
            domain=["sensor", "input_number", "number"],
        )
    )
    if suggested_value:
        return vol.Schema(
            {
                vol.Optional(
                    CONF_EXTERNAL_TEMP_ENTITY,
                    description={"suggested_value": suggested_value},
                ): entity_selector,
            }
        )
    return vol.Schema(
        {
            vol.Optional(CONF_EXTERNAL_TEMP_ENTITY): entity_selector,
        }
    )


_LOGGER = logging.getLogger(__name__)

# Everything except the IP address lives in a collapsed "Advanced settings"
# section: the defaults work for almost every adapter.
CONF_ADVANCED = "advanced"


def _connection_schema(
    *,
    host: str | None = None,
    encryption_key: str = DEFAULT_ENCRYPTION_KEY,
    admin_username: str = DEFAULT_ADMIN_USERNAME,
    admin_password: str = DEFAULT_ADMIN_PASSWORD,
    scan_interval: int = DEFAULT_SCAN_INTERVAL,
    optimistic_updates: bool = DEFAULT_OPTIMISTIC_UPDATES,
    experimental_features: bool = False,
) -> vol.Schema:
    """Schema for the connection form: IP address plus a collapsed advanced section."""
    host_key = vol.Required(CONF_HOST) if host is None else vol.Required(CONF_HOST, default=host)
    advanced = vol.Schema(
        {
            vol.Optional(CONF_ENCRYPTION_KEY, default=encryption_key): str,
            vol.Optional(CONF_ADMIN_USERNAME, default=admin_username): str,
            vol.Optional(CONF_ADMIN_PASSWORD, default=admin_password): str,
            vol.Optional(CONF_SCAN_INTERVAL, default=scan_interval): vol.All(
                vol.Coerce(int), vol.Range(min=10, max=300)
            ),
            vol.Optional(CONF_OPTIMISTIC_UPDATES, default=optimistic_updates): bool,
            vol.Optional(CONF_EXPERIMENTAL_FEATURES, default=experimental_features): bool,
        }
    )
    return vol.Schema(
        {
            host_key: str,
            vol.Optional(CONF_ADVANCED, default={}): section(advanced, {"collapsed": True}),
        }
    )


def _flatten(user_input: dict[str, Any]) -> dict[str, Any]:
    """Merge the advanced section into the top level, the shape stored in entry.data."""
    data = dict(user_input)
    data.update(data.pop(CONF_ADVANCED, None) or {})
    return data


def _form_defaults(data: dict[str, Any]) -> dict[str, Any]:
    """Turn flat connection data back into _connection_schema keyword arguments."""
    keys = (
        CONF_HOST,
        CONF_ENCRYPTION_KEY,
        CONF_ADMIN_USERNAME,
        CONF_ADMIN_PASSWORD,
        CONF_SCAN_INTERVAL,
        CONF_OPTIMISTIC_UPDATES,
        CONF_EXPERIMENTAL_FEATURES,
    )
    return {key: data[key] for key in keys if key in data}


STEP_USER_DATA_SCHEMA = _connection_schema()


async def validate_input(hass: HomeAssistant, data: dict[str, Any]) -> dict[str, Any]:
    """Validate the user input allows us to connect."""
    _LOGGER.debug("Starting validation for host: %s", data[CONF_HOST])

    encryption_key = data.get(CONF_ENCRYPTION_KEY, DEFAULT_ENCRYPTION_KEY)
    _LOGGER.debug("Using encryption key: %s", encryption_key)

    api = MitsubishiAPI(device_host_port=data[CONF_HOST], encryption_key=encryption_key)
    controller = MitsubishiController(api=api)

    try:
        # Test connection
        _LOGGER.debug("Attempting to fetch status from device")
        try:
            state = await hass.async_add_executor_job(controller.fetch_status)
        except Exception as e:
            _LOGGER.error("Failed to fetch status from device")
            raise CannotConnect from e

        # Get device info for unique_id
        _LOGGER.debug("Status: %s", state)
        await hass.async_add_executor_job(api.close)

        return {
            "title": f"Mitsubishi AC ({state.mac or data[CONF_HOST]})",
            "unique_id": state.mac or state.serial or data[CONF_HOST],
        }

    except Exception as e:
        _LOGGER.error("Exception during validation: %s", str(e), exc_info=True)
        await hass.async_add_executor_job(api.close)
        raise CannotConnect from e


class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Mitsubishi Air Conditioner."""

    VERSION = 1
    MINOR_VERSION = 1

    def __init__(self) -> None:
        """Initialize the config flow."""
        super().__init__()
        self._connection_data: dict[str, Any] = {}
        self._experimental_features: bool = False
        self._optimistic_updates: bool = DEFAULT_OPTIMISTIC_UPDATES
        self._device_info: dict[str, Any] = {}

    @staticmethod
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> config_entries.OptionsFlow:
        """Create the options flow."""
        return OptionsFlowHandler(config_entry)

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> Any:
        """Handle the initial step."""
        _LOGGER.debug("Config flow async_step_user called with input: %s", user_input)
        errors: dict[str, str] = {}
        data_schema = STEP_USER_DATA_SCHEMA

        if user_input is not None:
            _LOGGER.debug("Processing user input for config flow")
            user_input = _flatten(user_input)
            # Show the entered values again if validation fails.
            data_schema = _connection_schema(**_form_defaults(user_input))
            try:
                # Extract experimental features flag
                self._experimental_features = user_input.pop(CONF_EXPERIMENTAL_FEATURES, False)
                self._optimistic_updates = user_input.pop(
                    CONF_OPTIMISTIC_UPDATES, DEFAULT_OPTIMISTIC_UPDATES
                )

                _LOGGER.debug("Calling validate_input")
                info = await validate_input(self.hass, user_input)
                _LOGGER.debug("Validation successful, info: %s", info)

                # Check if already configured
                await self.async_set_unique_id(info["unique_id"])
                self._abort_if_unique_id_configured()

                # Store for later
                self._connection_data = user_input
                self._device_info = info

                # If experimental features enabled, go to step 2
                if self._experimental_features:
                    return await self.async_step_experimental()

                # Otherwise, create entry directly
                return self._create_entry(external_temp_entity=None)

            except CannotConnect:
                _LOGGER.error("Cannot connect to device")
                errors["base"] = "cannot_connect"
            except AbortFlow:
                # Re-raise AbortFlow to allow proper flow termination
                raise
            except Exception:  # pylint: disable=broad-except
                _LOGGER.exception("Unexpected exception")
                errors["base"] = "unknown"
        else:
            _LOGGER.debug("No user input provided, showing form")

        _LOGGER.debug("Showing config form with errors: %s", errors)
        return self.async_show_form(step_id="user", data_schema=data_schema, errors=errors)

    async def async_step_experimental(self, user_input: dict[str, Any] | None = None) -> Any:
        """Step 2: Configure experimental features (external temperature sensor)."""
        if user_input is not None:
            external_temp_entity = user_input.get(CONF_EXTERNAL_TEMP_ENTITY)
            return self._create_entry(external_temp_entity=external_temp_entity)

        return self.async_show_form(step_id="experimental", data_schema=_get_experimental_schema())

    def _create_entry(self, external_temp_entity: str | None) -> Any:
        """Create the config entry with options."""
        _LOGGER.debug("Creating config entry")

        # Build options
        options: dict[str, Any] = {
            CONF_EXPERIMENTAL_FEATURES: self._experimental_features,
            CONF_OPTIMISTIC_UPDATES: self._optimistic_updates,
        }
        if self._experimental_features and external_temp_entity:
            options[CONF_EXTERNAL_TEMP_ENTITY] = external_temp_entity

        return self.async_create_entry(
            title=self._device_info["title"],
            data=self._connection_data,
            options=options,
        )


class OptionsFlowHandler(config_entries.OptionsFlow):
    """Handle options flow for the Mitsubishi integration."""

    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        """Initialize options flow."""
        super().__init__()
        self._config_entry = config_entry
        self._connection_data: dict[str, Any] = {}
        self._experimental_features: bool = False
        self._optimistic_updates: bool = DEFAULT_OPTIMISTIC_UPDATES

    @property
    def config_entry(self) -> config_entries.ConfigEntry:
        """Return the config entry."""
        return self._config_entry

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> Any:
        """Step 1: Connection settings and experimental features toggle."""
        errors: dict[str, str] = {}

        if user_input is not None:
            _LOGGER.debug("Processing options step init: %s", user_input)
            user_input = _flatten(user_input)
            try:
                # Extract experimental features flag
                self._experimental_features = user_input.pop(CONF_EXPERIMENTAL_FEATURES, False)
                self._optimistic_updates = user_input.pop(
                    CONF_OPTIMISTIC_UPDATES, DEFAULT_OPTIMISTIC_UPDATES
                )

                # Validate the connection configuration
                _LOGGER.debug("Validating new configuration")
                await validate_input(self.hass, user_input)
                _LOGGER.debug("Validation successful for options")

                # Store connection data for later
                self._connection_data = user_input

                # If experimental features enabled, go to step 2 for entity selection
                if self._experimental_features:
                    return await self.async_step_experimental()

                # Otherwise, save and finish
                return await self._async_save_options(external_temp_entity=None)

            except CannotConnect:
                _LOGGER.error("Cannot connect to device with new settings")
                errors["base"] = "cannot_connect"
            except Exception:  # pylint: disable=broad-except
                _LOGGER.exception("Unexpected exception in options flow")
                errors["base"] = "unknown"

        # Show the current settings as defaults
        current = {
            **_form_defaults(dict(self.config_entry.data)),
            CONF_EXPERIMENTAL_FEATURES: self.config_entry.options.get(
                CONF_EXPERIMENTAL_FEATURES, False
            ),
            CONF_OPTIMISTIC_UPDATES: self.config_entry.options.get(
                CONF_OPTIMISTIC_UPDATES, DEFAULT_OPTIMISTIC_UPDATES
            ),
        }
        current.setdefault(CONF_HOST, "")
        options_schema = _connection_schema(**current)

        return self.async_show_form(step_id="init", data_schema=options_schema, errors=errors)

    async def async_step_experimental(self, user_input: dict[str, Any] | None = None) -> Any:
        """Step 2: Configure experimental features (external temperature sensor)."""
        if user_input is not None:
            external_temp_entity = user_input.get(CONF_EXTERNAL_TEMP_ENTITY)
            return await self._async_save_options(external_temp_entity=external_temp_entity)

        current_external_temp_entity = self.config_entry.options.get(CONF_EXTERNAL_TEMP_ENTITY, "")

        return self.async_show_form(
            step_id="experimental",
            data_schema=_get_experimental_schema(current_external_temp_entity or None),
        )

    async def _async_save_options(self, external_temp_entity: str | None) -> Any:
        """Save connection data and options."""
        # Build new options FIRST (before any reload)
        new_options: dict[str, Any] = {
            CONF_EXPERIMENTAL_FEATURES: self._experimental_features,
            CONF_OPTIMISTIC_UPDATES: self._optimistic_updates,
        }
        if self._experimental_features:
            # Only preserve experimental settings when experimental features are enabled
            if external_temp_entity:
                new_options[CONF_EXTERNAL_TEMP_ENTITY] = external_temp_entity
            # Preserve remote_temp_mode from existing options
            if CONF_REMOTE_TEMP_MODE in self.config_entry.options:
                new_options[CONF_REMOTE_TEMP_MODE] = self.config_entry.options[
                    CONF_REMOTE_TEMP_MODE
                ]
        # When experimental features are disabled, don't preserve remote_temp_mode
        # This ensures a clean state when the feature is turned off

        # Update config entry data (connection settings) before reload
        self.hass.config_entries.async_update_entry(
            self.config_entry,
            data=self._connection_data,
        )

        # Trigger reload of the integration to apply changes
        await self.hass.config_entries.async_reload(self.config_entry.entry_id)

        # Return options - HA's options flow will save these to config_entry.options
        # IMPORTANT: async_create_entry(data=...) sets config_entry.options, so we must
        # return the options here, not an empty dict
        return self.async_create_entry(title="", data=new_options)


class CannotConnect(HomeAssistantError):
    """Error to indicate we cannot connect."""
