"""Fire `ble_stranger_detected` when an unknown BLE device is heard louder outside than inside."""
from datetime import timedelta

import voluptuous as vol
from bluetooth_data_tools import monotonic_time_coarse

from homeassistant.components import bluetooth
from homeassistant.config_entries import SOURCE_IMPORT, ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv, issue_registry as ir
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.typing import ConfigType

from .const import (
    CONF_ADDRESS,
    CONF_COOLDOWN,
    CONF_KNOWN_ADDRESSES,
    CONF_KNOWN_TRACKERS,
    CONF_MARGIN,
    CONF_OUTDOOR_SCANNERS,
    CONF_RSSI_MIN,
    DOMAIN,
)

FRESH = 15  # s: ignore adverts older than this

# Only read once, to import an old YAML setup into a config entry.
CONFIG_SCHEMA = vol.Schema(
    {
        DOMAIN: vol.Schema(
            {
                vol.Required(CONF_OUTDOOR_SCANNERS): vol.All(cv.ensure_list, [cv.string]),
                vol.Optional(CONF_RSSI_MIN): int,
                vol.Optional(CONF_MARGIN): int,
                vol.Optional(CONF_COOLDOWN): int,
                vol.Optional(CONF_KNOWN_TRACKERS): cv.entity_ids,
                vol.Optional(CONF_KNOWN_ADDRESSES): vol.All(cv.ensure_list, [cv.string]),
            }
        )
    },
    extra=vol.ALLOW_EXTRA,
)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Import a YAML setup, if there is one."""
    if DOMAIN in config:
        ir.async_create_issue(
            hass,
            DOMAIN,
            "deprecated_yaml",
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="deprecated_yaml",
        )
        # Aborts by itself when a config entry already exists (single_config_entry).
        hass.async_create_task(
            hass.config_entries.flow.async_init(
                DOMAIN, context={"source": SOURCE_IMPORT}, data=config[DOMAIN]
            )
        )
    return True


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Upgrade settings saved by older versions."""
    if entry.version > 1:
        return False
    if entry.minor_version < 2:
        # 1.1 stored known addresses as bare strings; 1.2 stores {address, name}.
        from .config_flow import known_device

        options = dict(entry.options)
        options[CONF_KNOWN_ADDRESSES] = [
            known_device(a) for a in options.get(CONF_KNOWN_ADDRESSES, [])
        ]
        hass.config_entries.async_update_entry(entry, options=options, minor_version=2)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Start watching."""
    cfg = entry.options
    outdoor = set(cfg[CONF_OUTDOOR_SCANNERS])
    static_known = {d[CONF_ADDRESS] for d in cfg[CONF_KNOWN_ADDRESSES]}
    fired: dict[str, float] = {}

    @callback
    def poll(_now) -> None:
        now = monotonic_time_coarse()
        scanners = bluetooth.async_current_scanners(hass)
        known = static_known | {s.source.upper() for s in scanners}
        for ent in cfg[CONF_KNOWN_TRACKERS]:
            if (st := hass.states.get(ent)) and (a := st.attributes.get("current_address")):
                known.add(a.upper())

        seen: dict[str, list] = {}  # addr -> [outdoor rssi, indoor rssi, adv]
        for sc in scanners:
            is_out = sc.source.upper() in outdoor
            stamps = sc.discovered_device_timestamps
            for addr, (_dev, adv) in sc.discovered_devices_and_advertisement_data.items():
                if now - stamps.get(addr, 0) > FRESH:
                    continue
                row = seen.setdefault(addr.upper(), [-127, -127, adv])
                i = 0 if is_out else 1
                if adv.rssi > row[i]:
                    row[i] = adv.rssi
                    if is_out:
                        row[2] = adv

        for addr, (out_r, in_r, adv) in seen.items():
            if addr in known or out_r < cfg[CONF_RSSI_MIN] or out_r < in_r + cfg[CONF_MARGIN]:
                continue
            if now - fired.get(addr, -1e9) < cfg[CONF_COOLDOWN]:
                continue
            fired[addr] = now
            hass.bus.async_fire(
                f"{DOMAIN}_detected",
                {
                    "address": addr,
                    "rssi": out_r,
                    "indoor_rssi": in_r,
                    "name": adv.local_name,
                    "manufacturer_ids": list(adv.manufacturer_data),
                },
            )
        for addr in [a for a, t in fired.items() if now - t > cfg[CONF_COOLDOWN]]:
            del fired[addr]

    entry.async_on_unload(async_track_time_interval(hass, poll, timedelta(seconds=5)))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Stop watching (the timer is removed by async_on_unload)."""
    return True
