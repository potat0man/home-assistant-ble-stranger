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
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
)

from .const import (
    CONF_COOLDOWN,
    CONF_KNOWN_ADDRESSES,
    CONF_KNOWN_TRACKERS,
    CONF_MARGIN,
    CONF_OUTDOOR_SCANNERS,
    CONF_RSSI_MIN,
    DEFAULTS,
    DOMAIN,
)

TITLE = "BLE Stranger"
MAC = re.compile(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}")


def _scanner_names(hass: HomeAssistant) -> dict[str, str]:
    """Return {source address: name} of the Bluetooth scanners online right now."""
    if "bluetooth" not in hass.config.components:
        return {}
    return {s.source.upper(): s.name for s in bluetooth.async_current_scanners(hass)}


def _schema(scanners: dict[str, str]) -> vol.Schema:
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
            vol.Optional(CONF_KNOWN_ADDRESSES): TextSelector(TextSelectorConfig(multiple=True)),
        }
    )


def _normalize(data: dict[str, Any]) -> dict[str, Any]:
    """Fill in defaults and unify types and address spelling."""
    options = {**DEFAULTS, **data}
    for key in (CONF_RSSI_MIN, CONF_MARGIN, CONF_COOLDOWN):
        options[key] = int(options[key])
    options[CONF_KNOWN_TRACKERS] = list(options[CONF_KNOWN_TRACKERS])
    options[CONF_OUTDOOR_SCANNERS] = [s.upper() for s in options[CONF_OUTDOOR_SCANNERS]]
    options[CONF_KNOWN_ADDRESSES] = list(
        dict.fromkeys(
            format_mac(a.strip()).upper() for a in options[CONF_KNOWN_ADDRESSES] if a.strip()
        )
    )
    return options


def _errors(options: dict[str, Any]) -> dict[str, str]:
    """Validate normalized options."""
    errors = {}
    if not options[CONF_OUTDOOR_SCANNERS]:
        errors[CONF_OUTDOOR_SCANNERS] = "no_outdoor_scanner"
    if not all(MAC.fullmatch(a) for a in options[CONF_KNOWN_ADDRESSES]):
        errors[CONF_KNOWN_ADDRESSES] = "invalid_address"
    return errors


class BleStrangerConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up BLE Stranger from the UI."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> "BleStrangerOptionsFlow":
        """Return the options flow."""
        return BleStrangerOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the settings."""
        errors: dict[str, str] = {}
        if user_input is not None:
            options = _normalize(user_input)
            if not (errors := _errors(options)):
                return self.async_create_entry(title=TITLE, data={}, options=options)

        if not (scanners := _scanner_names(self.hass)):
            return self.async_abort(reason="no_scanners")
        # The frontend ticks the first proxy by itself unless an empty list is suggested.
        suggested = {CONF_OUTDOOR_SCANNERS: [], **(DEFAULTS if user_input is None else user_input)}
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(_schema(scanners), suggested),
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
        if user_input is not None:
            options = _normalize(user_input)
            if not (errors := _errors(options)):
                return self.async_create_entry(data=options)

        current = self.config_entry.options
        # Keep configured proxies selectable while they are offline.
        scanners = {s: s for s in current[CONF_OUTDOOR_SCANNERS]} | _scanner_names(self.hass)
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                _schema(scanners), current if user_input is None else user_input
            ),
            errors=errors,
        )
