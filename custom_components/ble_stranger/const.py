"""Constants for BLE Stranger."""

DOMAIN = "ble_stranger"

CONF_OUTDOOR_SCANNERS = "outdoor_scanners"
CONF_RSSI_MIN = "rssi_min"
CONF_MARGIN = "margin"
CONF_COOLDOWN = "cooldown"
CONF_KNOWN_TRACKERS = "known_trackers"
CONF_KNOWN_ADDRESSES = "known_addresses"
CONF_ADD_NEARBY = "add_nearby"
CONF_ADDRESS = "address"
CONF_NAME = "name"

DEFAULTS = {
    CONF_RSSI_MIN: -65,
    CONF_MARGIN: 5,
    CONF_COOLDOWN: 600,
    CONF_KNOWN_TRACKERS: [],
    CONF_KNOWN_ADDRESSES: [],
}
