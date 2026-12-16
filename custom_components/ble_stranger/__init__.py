"""Fire `ble_stranger_detected` when an unknown BLE device is heard louder outside than inside."""
from datetime import timedelta

import voluptuous as vol
from bluetooth_data_tools import monotonic_time_coarse

from homeassistant.components import bluetooth
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.event import async_track_time_interval

DOMAIN = "ble_stranger"
FRESH = 15  # s: ignore adverts older than this

CONFIG_SCHEMA = vol.Schema(
    {
        DOMAIN: vol.Schema(
            {
                vol.Required("outdoor_scanners"): vol.All(cv.ensure_list, [cv.string]),
                vol.Optional("rssi_min", default=-65): int,
                vol.Optional("margin", default=5): int,
                vol.Optional("cooldown", default=600): int,
                vol.Optional("known_trackers", default=[]): cv.entity_ids,
                vol.Optional("known_addresses", default=[]): vol.All(cv.ensure_list, [cv.string]),
            }
        )
    },
    extra=vol.ALLOW_EXTRA,
)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    cfg = config[DOMAIN]
    outdoor = {s.upper() for s in cfg["outdoor_scanners"]}
    static_known = {a.upper() for a in cfg["known_addresses"]}
    fired: dict[str, float] = {}

    @callback
    def poll(_now) -> None:
        now = monotonic_time_coarse()
        scanners = bluetooth.async_current_scanners(hass)
        known = static_known | {s.source.upper() for s in scanners}
        for ent in cfg["known_trackers"]:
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
            if addr in known or out_r < cfg["rssi_min"] or out_r < in_r + cfg["margin"]:
                continue
            if now - fired.get(addr, -1e9) < cfg["cooldown"]:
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
        for addr in [a for a, t in fired.items() if now - t > cfg["cooldown"]]:
            del fired[addr]

    async_track_time_interval(hass, poll, timedelta(seconds=5))
    return True
