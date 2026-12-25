"""Tests of what is reported, and what is not."""

from __future__ import annotations

from unittest.mock import patch

from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ble_stranger.const import DOMAIN
from homeassistant.const import EVENT_HOMEASSISTANT_FINAL_WRITE
from homeassistant.core import HomeAssistant

from .conftest import ADAPTER, INDOOR, OUTDOOR, World

STRANGER = "D4:11:22:33:44:55"


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_stranger(hass: HomeAssistant, world: World, entry) -> None:
    """A device that is loud outside is reported once, with where it was heard."""
    await _setup(hass, entry)
    world.hear(OUTDOOR, STRANGER, -58, "Speaker")
    world.hear(INDOOR, STRANGER, -80)
    assert await world.wait(1) == [
        {
            "address": STRANGER,
            "rssi": -58,
            "indoor_rssi": -80,
            "proxy": "Porch",
            "name": "Speaker",
            "manufacturer_ids": [76],
        }
    ]
    assert await world.wait(5) == []


async def test_not_a_stranger(hass: HomeAssistant, world: World, entry) -> None:
    """Too weak, louder inside, too old, or known."""
    known = "D4:00:00:00:00:01"
    options = {**entry.options, "known_addresses": [{"address": known, "name": "TV"}]}
    hass.config_entries.async_update_entry(entry, options=options)
    await _setup(hass, entry)
    world.hear(OUTDOOR, STRANGER, -66)
    world.hear(OUTDOOR, "D4:00:00:00:00:02", -50)
    world.hear(INDOOR, "D4:00:00:00:00:02", -54)
    world.hear(OUTDOOR, known, -40)
    world.hear(OUTDOOR, INDOOR, -40)  # A proxy is a Bluetooth device as well.
    assert await world.wait(1) == []
    world.hear(OUTDOOR, STRANGER, -50)
    assert await world.wait(16) == []


async def test_loudest_outdoor_proxy(hass: HomeAssistant, world: World, entry) -> None:
    """With several outdoor proxies, the one that is closest is named."""
    garden = "AA:AA:AA:AA:AA:04"
    world.add_proxy(garden, "Garden")
    options = {**entry.options, "outdoor_scanners": [OUTDOOR, garden]}
    hass.config_entries.async_update_entry(entry, options=options)
    await _setup(hass, entry)
    world.hear(OUTDOOR, STRANGER, -60)
    world.hear(garden, STRANGER, -45)
    assert [(e["proxy"], e["rssi"]) for e in await world.wait(1)] == [("Garden", -45)]


async def test_adapter_inside(hass: HomeAssistant, world: World, entry) -> None:
    """A device next to an indoor Bluetooth adapter is not a stranger."""
    world.add_adapter(ADAPTER, {STRANGER: -40})
    await _setup(hass, entry)
    world.hear(OUTDOOR, STRANGER, -58)
    assert await world.wait(1) == []


async def test_adapter_outside(hass: HomeAssistant, world: World, entry) -> None:
    """An adapter can be the outdoor scanner."""
    world.add_adapter(ADAPTER, {STRANGER: -40})
    options = {**entry.options, "outdoor_scanners": [ADAPTER]}
    hass.config_entries.async_update_entry(entry, options=options)
    await _setup(hass, entry)
    assert [(e["address"], e["rssi"]) for e in await world.wait(1)] == [(STRANGER, -40)]


async def test_cooldown(hass: HomeAssistant, world: World, entry) -> None:
    """A device is only reported again after it was gone for the whole cooldown."""
    await _setup(hass, entry)
    world.hear(OUTDOOR, STRANGER, -50)
    assert len(await world.wait(1)) == 1
    for _ in range(3):  # It stays for 27 minutes.
        for _ in range(60):
            world.hear(OUTDOOR, STRANGER, -50)
            assert await world.wait(9) == []
    await world.wait(500)
    world.hear(OUTDOOR, STRANGER, -50)
    assert await world.wait(1) == []
    await world.wait(601)
    world.hear(OUTDOOR, STRANGER, -50)
    assert len(await world.wait(1)) == 1


async def test_settings_keep_cooldown(hass: HomeAssistant, world: World, entry) -> None:
    """Saving the settings does not report everything again."""
    await _setup(hass, entry)
    world.hear(OUTDOOR, STRANGER, -50)
    assert len(await world.wait(1)) == 1
    assert await hass.config_entries.async_reload(entry.entry_id)
    assert await world.wait(1) == []


async def test_restart_keeps_cooldown(
    hass: HomeAssistant, world: World, entry, hass_storage
) -> None:
    """A restart does not report everything again, also when the computer restarted."""
    with patch("custom_components.ble_stranger.time.time", lambda: 5_000_000 + world.now):
        await _setup(hass, entry)
        world.hear(OUTDOOR, STRANGER, -50)
        assert len(await world.wait(1)) == 1
        hass.bus.async_fire(EVENT_HOMEASSISTANT_FINAL_WRITE)
        await hass.async_block_till_done()
        assert hass_storage[DOMAIN]["data"] == {STRANGER: 5_001_001}

    # A new process, 100 s later, with a monotonic clock that started again.
    await hass.config_entries.async_unload(entry.entry_id)
    del hass.data[DOMAIN]
    world.now = 20.0
    with patch("custom_components.ble_stranger.time.time", lambda: 5_001_081 + world.now):
        await _setup(hass, entry)
        world.scanners[OUTDOOR]._previous_service_info.clear()
        world.hear(OUTDOOR, STRANGER, -50)
        world.hear(OUTDOOR, "D4:00:00:00:00:09", -50)
        assert [e["address"] for e in await world.wait(1)] == ["D4:00:00:00:00:09"]


async def test_remove(hass: HomeAssistant, world: World, entry, hass_storage) -> None:
    """Removing the integration leaves nothing behind."""
    await _setup(hass, entry)
    world.hear(OUTDOOR, STRANGER, -50)
    await world.wait(1)
    await hass.config_entries.async_remove(entry.entry_id)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_FINAL_WRITE)
    await hass.async_block_till_done()
    assert DOMAIN not in hass_storage
