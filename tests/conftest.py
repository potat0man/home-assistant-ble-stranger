"""Fixtures for the BLE Stranger tests: a clock, and scanners like Home Assistant's own."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from bleak.backends.device import BLEDevice
from bleak.backends.scanner import AdvertisementData
from habluetooth import (
    BaseHaRemoteScanner,
    BaseHaScanner,
    BluetoothScanningMode,
    HaScanner,
)
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_capture_events,
    async_fire_time_changed,
)

from custom_components.ble_stranger.const import DEFAULTS, DOMAIN
from homeassistant.components import bluetooth
from homeassistant.core import CALLBACK_TYPE, HomeAssistant
from homeassistant.util import dt as dt_util

OUTDOOR = "AA:AA:AA:AA:AA:01"
INDOOR = "AA:AA:AA:AA:AA:02"
ADAPTER = "AA:AA:AA:AA:AA:03"


class World:
    """The devices around the house, as each scanner hears them."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.now = 1_000.0
        self.events = async_capture_events(hass, f"{DOMAIN}_detected")
        self.scanners: dict[str, BaseHaRemoteScanner] = {}
        self.cleanup: list[CALLBACK_TYPE] = []

    def add_proxy(self, source: str, name: str) -> None:
        """Add a proxy such as ESPHome or Shelly."""
        scanner = BaseHaRemoteScanner(source, name, None, False)
        self._register(scanner)
        self.scanners[source] = scanner

    def _register(self, scanner: BaseHaScanner) -> None:
        self.cleanup += [
            scanner.async_setup(),
            bluetooth.async_register_scanner(self.hass, scanner),
        ]

    def add_adapter(self, source: str, heard: dict[str, int]) -> None:
        """Add an adapter of this computer, which does not say when it heard a device."""
        scanner = HaScanner(BluetoothScanningMode.ACTIVE, "hci0", source)
        found = {
            address: (
                BLEDevice(address, None, {}),
                AdvertisementData(None, {}, {}, [], None, rssi, ()),
            )
            for address, rssi in heard.items()
        }
        scanner.scanner = SimpleNamespace(
            discovered_devices_and_advertisement_data=found,
            discovered_devices=[device for device, _ in found.values()],
        )
        self._register(scanner)

    def hear(self, source: str, address: str, rssi: int, name: str | None = None) -> None:
        """Let a proxy hear a device now."""
        self.scanners[source]._async_on_advertisement(
            address, rssi, name, [], {}, {76: b"\x10"}, None, {}, self.now
        )

    async def wait(self, seconds: float) -> list[dict]:
        """Let time pass, look once, and return what was reported."""
        self.now += seconds
        self.events.clear()
        async_fire_time_changed(self.hass, dt_util.utcnow() + timedelta(seconds=6))
        await self.hass.async_block_till_done()
        return [event.data for event in self.events]


@pytest.fixture(autouse=True)
def allow_custom_integration(enable_custom_integrations, enable_bluetooth) -> None:
    """Load the integration from this repository, with Bluetooth."""


@pytest.fixture
async def world(hass: HomeAssistant, enable_bluetooth) -> AsyncGenerator[World]:
    """Return the house, with an outdoor and an indoor proxy."""
    world = World(hass)
    with patch("custom_components.ble_stranger.monotonic_time_coarse", lambda: world.now):
        world.add_proxy(OUTDOOR, "Porch")
        world.add_proxy(INDOOR, "Hall")
        yield world
        for cleanup in reversed(world.cleanup):
            cleanup()


@pytest.fixture
def entry(hass: HomeAssistant) -> MockConfigEntry:
    """Return an entry with the default settings."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        minor_version=2,
        options={**DEFAULTS, "outdoor_scanners": [OUTDOOR]},
    )
    entry.add_to_hass(hass)
    return entry
