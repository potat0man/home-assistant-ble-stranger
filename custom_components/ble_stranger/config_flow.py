"""UI setup and options for BLE Stranger."""
import re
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

TITLE = "BLE Stranger"
MAC = re.compile(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}")
APPLE = 76


def _scanner_names(hass: HomeAssistant) -> dict[str, str]:
    """Return {source address: name} of the Bluetooth scanners online right now."""
    if "bluetooth" not in hass.config.components:
        return {}
    return {s.source.upper(): s.name for s in bluetooth.async_current_scanners(hass)}


def _nearby(hass: HomeAssistant, skip: set[str]) -> dict[str, tuple[str, str]]:
    """Return {address: (name, label)} of devices heard now, as in the advertisement monitor."""
    if "bluetooth" not in hass.config.components:
        return {}
    found = {}
    for info in sorted(
        bluetooth.async_discovered_service_info(hass, connectable=False), key=lambda i: -i.rssi
    ):
        address = info.address.upper()
        if address in skip or address in found or not MAC.fullmatch(address):
            continue
        name = info.name if info.name.upper().replace("-", ":") != address else ""
        label = f"{name or 'Unnamed device'} ({address}) · {info.rssi} dBm"
        # Random resolvable addresses (and nearly all Apple devices) change every ~15 minutes.
        if int(address[:2], 16) & 0xC0 == 0x40 or APPLE in info.manufacturer_data:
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


def _skip(hass: HomeAssistant, scanners: dict[str, str], known: list[dict[str, str]]) -> set[str]:
    """Addresses not worth offering in the picker: proxies and devices already known."""
    return set(scanners) | {d[CONF_ADDRESS] for d in known}


class BleStrangerConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up BLE Stranger from the UI."""

    VERSION = 1
    MINOR_VERSION = 2

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> "BleStrangerOptionsFlow":
        """Return the options flow."""
        return BleStrangerOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the settings."""
        errors: dict[str, str] = {}
        scanners = _scanner_names(self.hass)
        nearby = _nearby(self.hass, set(scanners))
        values: dict[str, Any] = DEFAULTS
        if user_input is not None:
            values = _normalize(user_input, nearby)
            if not (errors := _errors(values)):
                return self.async_create_entry(title=TITLE, data={}, options=values)

        if not scanners:
            return self.async_abort(reason="no_scanners")
        nearby = _nearby(self.hass, _skip(self.hass, scanners, values[CONF_KNOWN_ADDRESSES]))
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                _schema(scanners, nearby), _form_values(values)
            ),
            errors=errors,
        )

    async def async_step_import(self, import_data: dict[str, Any]) -> ConfigFlowResult:
        """Take over the settings from configuration.yaml."""
        return self.async_create_entry(title=TITLE, data={}, options=_normalize(import_data))


class BleStrangerOptionsFlow(OptionsFlowWithReload):
    """Change the settings later."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the settings."""
        errors: dict[str, str] = {}
        current = self.config_entry.options
        # Keep configured proxies selectable while they are offline.
        scanners = {s: s for s in current[CONF_OUTDOOR_SCANNERS]} | _scanner_names(self.hass)
        values: dict[str, Any] = dict(current)
        if user_input is not None:
            values = _normalize(user_input, _nearby(self.hass, set(scanners)))
            if not (errors := _errors(values)):
                return self.async_create_entry(data=values)

        nearby = _nearby(self.hass, _skip(self.hass, scanners, values[CONF_KNOWN_ADDRESSES]))
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                _schema(scanners, nearby), _form_values(values)
            ),
            errors=errors,
        )
