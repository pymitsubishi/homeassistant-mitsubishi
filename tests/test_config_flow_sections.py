"""Tests for the IP-address-first config form with a collapsed advanced section."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType, section
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.mitsubishi.config_flow import OptionsFlowHandler
from custom_components.mitsubishi.const import (
    CONF_ADMIN_PASSWORD,
    CONF_ADMIN_USERNAME,
    CONF_ENCRYPTION_KEY,
    CONF_EXPERIMENTAL_FEATURES,
    CONF_OPTIMISTIC_UPDATES,
    CONF_SCAN_INTERVAL,
    DEFAULT_ADMIN_PASSWORD,
    DEFAULT_ADMIN_USERNAME,
    DEFAULT_ENCRYPTION_KEY,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)

from . import TEST_SYSTEM_DATA


def _fields(schema) -> dict:
    """Map field name -> (marker, validator) for a voluptuous schema."""
    return {marker.schema: (marker, validator) for marker, validator in schema.schema.items()}


def _defaults(schema) -> dict:
    """Default value of every field, including those inside the advanced section."""
    result = {}
    for name, (marker, validator) in _fields(schema).items():
        if isinstance(validator, section):
            result.update(_defaults(validator.schema))
        elif callable(marker.default):
            result[name] = marker.default()
    return result


def _patch_device(fetch_status):
    controller = MagicMock()
    controller.fetch_status = fetch_status
    controller.is_atw = False
    return (
        patch("custom_components.mitsubishi.config_flow.MitsubishiAPI"),
        patch(
            "custom_components.mitsubishi.config_flow.MitsubishiController", return_value=controller
        ),
    )


@pytest.mark.asyncio
async def test_form_shows_only_the_ip_address(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )

    fields = _fields(result["data_schema"])
    assert list(fields) == ["host", "advanced"]
    advanced = fields["advanced"][1]
    assert isinstance(advanced, section)
    assert advanced.options["collapsed"] is True
    assert set(_fields(advanced.schema)) == {
        CONF_ENCRYPTION_KEY,
        CONF_ADMIN_USERNAME,
        CONF_ADMIN_PASSWORD,
        CONF_SCAN_INTERVAL,
        CONF_OPTIMISTIC_UPDATES,
        CONF_EXPERIMENTAL_FEATURES,
    }


@pytest.mark.asyncio
async def test_ip_address_alone_creates_entry_with_defaults(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    api, controller = _patch_device(MagicMock(return_value=TEST_SYSTEM_DATA))
    with (
        api,
        controller,
        patch("custom_components.mitsubishi.async_setup_entry", return_value=True),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"host": "192.168.1.100"}
        )

    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"] == {
        "host": "192.168.1.100",
        CONF_ENCRYPTION_KEY: DEFAULT_ENCRYPTION_KEY,
        CONF_ADMIN_USERNAME: DEFAULT_ADMIN_USERNAME,
        CONF_ADMIN_PASSWORD: DEFAULT_ADMIN_PASSWORD,
        CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL,
    }
    assert result["options"] == {CONF_EXPERIMENTAL_FEATURES: False, CONF_OPTIMISTIC_UPDATES: False}


@pytest.mark.asyncio
async def test_entered_values_are_kept_after_an_error(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    api, controller = _patch_device(MagicMock(side_effect=OSError("unreachable")))
    with api, controller:
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                "host": "10.0.0.7",
                "advanced": {CONF_SCAN_INTERVAL: 90, CONF_ENCRYPTION_KEY: "custom"},
            },
        )

    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}
    defaults = _defaults(result["data_schema"])
    assert defaults["host"] == "10.0.0.7"
    assert defaults[CONF_SCAN_INTERVAL] == 90
    assert defaults[CONF_ENCRYPTION_KEY] == "custom"
    assert defaults[CONF_ADMIN_USERNAME] == DEFAULT_ADMIN_USERNAME


@pytest.mark.asyncio
async def test_options_form_shows_current_settings(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={"host": "192.168.1.50", CONF_SCAN_INTERVAL: 45, CONF_ADMIN_USERNAME: "root"},
        options={CONF_EXPERIMENTAL_FEATURES: True, CONF_OPTIMISTIC_UPDATES: True},
    )
    flow = OptionsFlowHandler(entry)
    flow.hass = hass

    result = await flow.async_step_init()

    assert list(_fields(result["data_schema"])) == ["host", "advanced"]
    defaults = _defaults(result["data_schema"])
    assert defaults["host"] == "192.168.1.50"
    assert defaults[CONF_SCAN_INTERVAL] == 45
    assert defaults[CONF_ADMIN_USERNAME] == "root"
    assert defaults[CONF_ENCRYPTION_KEY] == DEFAULT_ENCRYPTION_KEY
    assert defaults[CONF_EXPERIMENTAL_FEATURES] is True
    assert defaults[CONF_OPTIMISTIC_UPDATES] is True


@pytest.mark.asyncio
async def test_options_form_accepts_the_section(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data={"host": "192.168.1.50"})
    flow = OptionsFlowHandler(entry)
    flow.hass = hass
    hass.config_entries.async_update_entry = MagicMock()
    hass.config_entries.async_reload = MagicMock()

    with patch("custom_components.mitsubishi.config_flow.validate_input", return_value={}):
        await flow.async_step_init(
            {
                "host": "192.168.1.51",
                "advanced": {CONF_SCAN_INTERVAL: 120, CONF_OPTIMISTIC_UPDATES: True},
            }
        )

    assert flow._connection_data == {"host": "192.168.1.51", CONF_SCAN_INTERVAL: 120}
    assert flow._optimistic_updates is True
