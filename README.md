BLE Stranger integration for Home Assistant

Fires a `ble_stranger_detected` event when an unknown Bluetooth LE device is heard close to your outdoor Bluetooth proxies and louder there than on any indoor proxy.

It reads the advertisements Home Assistant already collects from its Bluetooth proxies (ESPHome, Shelly), so it needs no extra hardware and creates no entities.

## How it works

Every 5 seconds it checks each proxy's recent advertisements (last 15 s). A device is reported when:

- an outdoor proxy hears it at `rssi_min` or stronger, and
- that is at least `margin` dB louder than on every indoor proxy in the last 60 s, and
- it is not a proxy itself, not in `known_addresses`, and not an address of a `known_trackers` device (all its rotating addresses are recognised, using the key in Private BLE Device), and
- the same address did not meet these conditions in the last `cooldown` seconds. A device that stays is reported once, and again only after it was gone that long.

## Install

Requires Home Assistant 2025.10 or newer.

Marketplace → three dots → Custom repositories → `potat0man/home-assistant-ble-stranger`, category Integration → install → restart.

## Configuration

Settings → Devices & services → Add integration → **BLE Stranger**. Change the settings later with the gear icon on the same page; they apply at once, without a restart.

| Setting | Default | |
| --- | --- | --- |
| Outdoor Bluetooth proxies | | The proxies that are outside. All others count as indoor. |
| Minimum signal strength (`rssi_min`) | -65 dBm | Weaker devices are ignored. |
| Louder outside than inside by (`margin`) | 5 dB | |
| Cooldown per address (`cooldown`) | 600 s | |
| Known phones and watches (`known_trackers`) | | Private BLE Device trackers to skip. |
| Add devices heard nearby | | Pick from the devices Home Assistant hears right now (the same list as Settings → Bluetooth → Advertisement monitor). They are added to the known devices with their broadcast name. |
| Known Bluetooth devices (`known_addresses`) | | Devices with a fixed address to skip, each with a name of your choice. |

Phones, Apple devices and some earbuds change their address every few minutes, so adding them by address only works briefly; the picker marks these "changes address". Use Known phones and watches for them.

Set the minimum signal strength above what your neighbours' devices read at the outdoor proxies, or they will trigger it.

### Upgrading from YAML

An existing `ble_stranger:` block is imported on the first start after the update. After that the YAML is ignored, and a notice under Settings → Repairs asks you to remove it.

## Event

`ble_stranger_detected` with `address`, `rssi` (outdoor), `indoor_rssi` (-127 = not heard inside), `name`, `manufacturer_ids` (76 = Apple).

```yaml
triggers:
  - trigger: event
    event_type: ble_stranger_detected
actions:
  - action: notify.notify
    data:
      message: "Unknown BLE device outside: {{ trigger.event.data.rssi }} dBm"
```

## Limits

- Only devices that advertise: iPhones, Apple Watches and AirPods do constantly; many Android phones don't.
- Phones rotate their address about every 15 minutes, so a phone that stays outside is reported again after each rotation.
