"""Helpers shared by the detector and the settings form."""
from collections.abc import Iterable

from bluetooth_data_tools import get_cipher_for_irk, resolve_private_address
from cryptography.hazmat.primitives.ciphers import Cipher

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er


def tracker_ciphers(hass: HomeAssistant, trackers: Iterable[str]) -> list[Cipher]:
    """Return what is needed to recognise every address of these Private BLE Device trackers."""
    registry = er.async_get(hass)
    ciphers = []
    for entity_id in trackers:
        entity = registry.async_get(entity_id)
        if not entity or entity.platform != "private_ble_device" or not entity.config_entry_id:
            continue
        entry = hass.config_entries.async_get_entry(entity.config_entry_id)
        if entry and (irk := entry.data.get("irk")):
            ciphers.append(get_cipher_for_irk(bytes.fromhex(irk)))
    return ciphers


def is_tracked(ciphers: Iterable[Cipher], address: str) -> bool:
    """Tell whether the address belongs to one of the trackers, current or not."""
    return len(address) == 17 and any(resolve_private_address(c, address) for c in ciphers)


def device_name(name: str | None, address: str) -> str:
    """Return a broadcast name, or "" when there is none (Home Assistant then uses the address)."""
    name = (name or "").replace("\0", "").strip()
    return "" if name.upper().replace("-", ":") == address else name
