"""Tests of the settings."""

from __future__ import annotations

from unittest.mock import patch

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ble_stranger.const import DOMAIN

from .conftest import INDOOR, OUTDOOR, World

SETTINGS = {"outdoor_scanners": [OUTDOOR], "rssi_min": -65, "margin": 5, "cooldown": 600}


async def test_setup(hass: HomeAssistant, world: World) -> None:
    """Devices heard nearby can be added with their name."""
    world.hear(INDOOR, "D4:00:00:00:00:01", -40, "Kitchen TV")
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**SETTINGS, "outdoor_scanners": []}
    )
    assert result["errors"] == {"outdoor_scanners": "no_outdoor_scanner"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**SETTINGS, "known_addresses": [{"address": "nonsense"}]}
    )
    assert result["errors"] == {"known_addresses": "invalid_address"}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**SETTINGS, "add_nearby": ["D4:00:00:00:00:01"]}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["options"]["known_addresses"] == [
        {"address": "D4:00:00:00:00:01", "name": "Kitchen TV"}
    ]
    assert result["options"]["known_trackers"] == []


async def test_no_scanner(hass: HomeAssistant) -> None:
    """Without Bluetooth there is nothing to set up."""
    with patch("custom_components.ble_stranger.config_flow.bluetooth.async_current_scanners", return_value=[]):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_USER}
        )
    assert result["reason"] == "no_scanners"


async def test_options(hass: HomeAssistant, world: World, entry) -> None:
    """Settings can be changed later."""
    assert await hass.config_entries.async_setup(entry.entry_id)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**SETTINGS, "rssi_min": -70, "known_addresses": [{"address": "d4-00-00-00-00-02"}]}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["rssi_min"] == -70
    assert entry.options["known_addresses"] == [{"address": "D4:00:00:00:00:02", "name": ""}]


async def test_yaml_import(hass: HomeAssistant, world: World) -> None:
    """The YAML of the first version is taken over."""
    config = {DOMAIN: {"outdoor_scanners": OUTDOOR.lower(), "known_addresses": "d4:00:00:00:00:03"}}
    assert await async_setup_component(hass, DOMAIN, config)
    await hass.async_block_till_done()
    (entry,) = hass.config_entries.async_entries(DOMAIN)
    assert entry.options["outdoor_scanners"] == [OUTDOOR]
    assert entry.options["known_addresses"] == [{"address": "D4:00:00:00:00:03", "name": ""}]


async def test_migration(hass: HomeAssistant, world: World) -> None:
    """Addresses from before names were added are kept."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        minor_version=1,
        options={**SETTINGS, "known_trackers": [], "known_addresses": ["D4:00:00:00:00:04"]},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert entry.minor_version == 2
    assert entry.options["known_addresses"] == [{"address": "D4:00:00:00:00:04", "name": ""}]
