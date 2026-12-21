"""UI setup and options for BLE Stranger."""
import re
from collections.abc import Iterable
from typing import Any

import voluptuous as vol

from homeassistant.components import bluetooth
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import format_mac
from homeassistant.helpers.selector import (
    EntityFilterSelectorConfig,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    ObjectSelector,
    ObjectSelectorConfig,
    ObjectSelectorField,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
)

from .const import (
    CONF_ADD_NEARBY,
    CONF_ADDRESS,
    CONF_COOLDOWN,
    CONF_KNOWN_ADDRESSES,
    CONF_KNOWN_TRACKERS,
    CONF_MARGIN,
    CONF_NAME,
    CONF_OUTDOOR_SCANNERS,
    CONF_RSSI_MIN,
    DEFAULTS,
    DOMAIN,
)
from .helpers import device_name, is_tracked, tracker_ciphers

TITLE = "BLE Stranger"
MAC = re.compile(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}")
APPLE = 76


def _scanner_name(hass: HomeAssistant, source: str, fallback: str) -> str:
    """Name a proxy after the device it runs on: a Shelly without a name calls itself just " (MAC)"."""
    entry = hass.config_entries.async_entry_for_domain_unique_id("bluetooth", source)
    device_id = entry and entry.data.get("source_device_id")
    device = dr.async_get(hass).async_get(device_id) if device_id else None
    name = device and (device.name_by_user or device.name)
    return f"{name} ({source})" if name else fallback


def _scanner_names(hass: HomeAssistant) -> dict[str, str]:
    """Return {source address: name} of the Bluetooth scanners online right now."""
    if "bluetooth" not in hass.config.components:
        return {}
    return {
        s.source.upper(): _scanner_name(hass, s.source, s.name)
        for s in bluetooth.async_current_scanners(hass)
    }


def _changes_address(address: str, manufacturer_ids: Iterable[int]) -> bool:
    """Tell whether this address is probably temporary."""
    first = int(address[:2], 16)
    if first & 0xC0 == 0x40 or APPLE in manufacturer_ids:  # resolvable, or nearly any Apple device
        return True
    return first & 0xC0 == 0 and first & 0x03 != 0  # random non-resolvable, not a vendor's address


def _nearby(
    hass: HomeAssistant, skip: set[str], trackers: Iterable[str]
) -> dict[str, tuple[str, str]]:
    """Return {address: (name, label)} of devices heard now, as in the advertisement monitor."""
    if "bluetooth" not in hass.config.components:
        return {}
    ciphers = tracker_ciphers(hass, trackers)
    found = {}
    for info in sorted(
        bluetooth.async_discovered_service_info(hass, connectable=False), key=lambda i: -i.rssi
    ):
        address = info.address.upper()
        if address in skip or address in found or not MAC.fullmatch(address):
            continue
        if is_tracked(ciphers, address):
            continue
        name = device_name(info.name, address)
        label = f"{name or 'Unnamed device'} ({address}) · {info.rssi} dBm"
        if _changes_address(address, info.manufacturer_data):
            label += " · changes address"
        found[address] = (name, label)
    # Named devices first, each group loudest first.
    return dict(sorted(found.items(), key=lambda i: not i[1][0]))


def _schema(scanners: dict[str, str], nearby: dict[str, tuple[str, str]]) -> vol.Schema:
    """Build the form, shared by setup and options."""
    return vol.Schema(
        {
            vol.Required(CONF_OUTDOOR_SCANNERS): SelectSelector(
                SelectSelectorConfig(
                    options=[
                        SelectOptionDict(value=source, label=name)
                        for source, name in sorted(scanners.items(), key=lambda i: i[1].lower())
                    ],
                    multiple=True,
                    mode=SelectSelectorMode.LIST,
                )
            ),
            vol.Required(CONF_RSSI_MIN): NumberSelector(
                NumberSelectorConfig(
                    min=-100, max=-20, step=1, unit_of_measurement="dBm", mode=NumberSelectorMode.SLIDER
                )
            ),
            vol.Required(CONF_MARGIN): NumberSelector(
                NumberSelectorConfig(
                    min=0, max=40, step=1, unit_of_measurement="dB", mode=NumberSelectorMode.SLIDER
                )
            ),
            vol.Required(CONF_COOLDOWN): NumberSelector(
                NumberSelectorConfig(
                    min=0, max=86400, step=1, unit_of_measurement="s", mode=NumberSelectorMode.BOX
                )
            ),
            vol.Optional(CONF_KNOWN_TRACKERS): EntitySelector(
                EntitySelectorConfig(
                    filter=EntityFilterSelectorConfig(
                        integration="private_ble_device", domain="device_tracker"
                    ),
                    multiple=True,
                )
            ),
            vol.Optional(CONF_ADD_NEARBY): SelectSelector(
                SelectSelectorConfig(
                    options=[
                        SelectOptionDict(value=address, label=label)
                        for address, (_name, label) in nearby.items()
                    ],
                    multiple=True,
                    mode=SelectSelectorMode.DROPDOWN,
                )
            ),
            vol.Optional(CONF_KNOWN_ADDRESSES): ObjectSelector(
                ObjectSelectorConfig(
                    multiple=True,
                    label_field=CONF_NAME,
                    description_field=CONF_ADDRESS,
                    translation_key=CONF_KNOWN_ADDRESSES,
                    fields={
                        CONF_NAME: ObjectSelectorField(
                            label="Name", required=False, selector=TextSelector().serialize()["selector"]
                        ),
                        CONF_ADDRESS: ObjectSelectorField(
                            label="Address", required=True, selector=TextSelector().serialize()["selector"]
                        ),
                    },
                )
            ),
        }
    )


def known_device(item: Any) -> dict[str, str]:
    """Turn a stored entry (a bare address from older versions, or a dict) into {address, name}."""
    if isinstance(item, str):
        item = {CONF_ADDRESS: item}
    raw = str(item.get(CONF_ADDRESS) or "").strip()
    address = format_mac(raw).upper() if raw else ""
    return {CONF_ADDRESS: address, CONF_NAME: str(item.get(CONF_NAME) or "").strip()}


def _normalize(data: dict[str, Any], nearby: dict[str, tuple[str, str]] | None = None) -> dict[str, Any]:
    """Fill in defaults, unify types and address spelling, and move picked devices into the list."""
    options = {**DEFAULTS, **data}
    for key in (CONF_RSSI_MIN, CONF_MARGIN, CONF_COOLDOWN):
        options[key] = int(options[key])
    options[CONF_KNOWN_TRACKERS] = list(options[CONF_KNOWN_TRACKERS])
    options[CONF_OUTDOOR_SCANNERS] = [s.upper() for s in options[CONF_OUTDOOR_SCANNERS]]

    known: dict[str, dict[str, str]] = {}
    picked = [
        {CONF_ADDRESS: a, CONF_NAME: (nearby or {}).get(a.upper(), ("", ""))[0]}
        for a in options.pop(CONF_ADD_NEARBY, None) or []
    ]
    for item in [*options[CONF_KNOWN_ADDRESSES], *picked]:
        device = known_device(item)
        if device[CONF_ADDRESS] and device[CONF_ADDRESS] not in known:
            known[device[CONF_ADDRESS]] = device
    options[CONF_KNOWN_ADDRESSES] = list(known.values())
    return options


def _errors(options: dict[str, Any]) -> dict[str, str]:
    """Validate normalized options."""
    errors = {}
    if not options[CONF_OUTDOOR_SCANNERS]:
        errors[CONF_OUTDOOR_SCANNERS] = "no_outdoor_scanner"
    if not all(MAC.fullmatch(d[CONF_ADDRESS]) for d in options[CONF_KNOWN_ADDRESSES]):
        errors[CONF_KNOWN_ADDRESSES] = "invalid_address"
    return errors


def _form_values(values: dict[str, Any]) -> dict[str, Any]:
    """Values to pre-fill; the nearby picker always starts empty."""
    # The frontend ticks the first proxy by itself unless an empty list is suggested.
    return {CONF_OUTDOOR_SCANNERS: [], **values, CONF_ADD_NEARBY: []}


def _offer(
    hass: HomeAssistant, scanners: dict[str, str], values: dict[str, Any]
) -> dict[str, tuple[str, str]]:
    """Devices for the picker: those nearby, without proxies and devices already known."""
    skip = set(scanners) | {d[CONF_ADDRESS] for d in values[CONF_KNOWN_ADDRESSES]}
    return _nearby(hass, skip, values[CONF_KNOWN_TRACKERS])


class BleStrangerConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up BLE Stranger from the UI."""

    VERSION = 1
    MINOR_VERSION = 2

    # What the picker offered, so a picked device keeps its name if it is gone by the time you submit.
    _offered: dict[str, tuple[str, str]] = {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> "BleStrangerOptionsFlow":
        """Return the options flow."""
        return BleStrangerOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the settings."""
        errors: dict[str, str] = {}
        scanners = _scanner_names(self.hass)
        values: dict[str, Any] = DEFAULTS
        if user_input is not None:
            values = _normalize(user_input, self._offered)
            if not (errors := _errors(values)):
                return self.async_create_entry(title=TITLE, data={}, options=values)

        if not scanners:
            return self.async_abort(reason="no_scanners")
        self._offered = _offer(self.hass, scanners, values)
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                _schema(scanners, self._offered), _form_values(values)
            ),
            errors=errors,
        )

    async def async_step_import(self, import_data: dict[str, Any]) -> ConfigFlowResult:
        """Take over the settings from configuration.yaml."""
        return self.async_create_entry(title=TITLE, data={}, options=_normalize(import_data))


class BleStrangerOptionsFlow(OptionsFlowWithReload):
    """Change the settings later."""

    _offered: dict[str, tuple[str, str]] = {}  # as in the config flow

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the settings."""
        errors: dict[str, str] = {}
        current = self.config_entry.options
        # Keep configured proxies selectable while they are offline.
        scanners = {
            s: _scanner_name(self.hass, s, s) for s in current[CONF_OUTDOOR_SCANNERS]
        } | _scanner_names(self.hass)
        values: dict[str, Any] = dict(current)
        if user_input is not None:
            values = _normalize(user_input, self._offered)
            if not (errors := _errors(values)):
                return self.async_create_entry(data=values)

        self._offered = _offer(self.hass, scanners, values)
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                _schema(scanners, self._offered), _form_values(values)
            ),
            errors=errors,
        )
