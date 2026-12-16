BLE Stranger integration for Home Assistant

Fires a `ble_stranger_detected` event when an unknown Bluetooth LE device is heard close to your outdoor Bluetooth proxies and louder there than on any indoor proxy.

It reads the advertisements Home Assistant already collects from its Bluetooth proxies (ESPHome, Shelly), so it needs no extra hardware and creates no entities.

## How it works

Every 5 seconds it checks each proxy's recent advertisements (last 15 s). A device is reported when:

- an outdoor proxy hears it at `rssi_min` or stronger, and
- that is at least `margin` dB louder than on every indoor proxy, and
- it is not a proxy itself, not in `known_addresses`, and not the `current_address` of a `known_trackers` entity (Private BLE Device trackers carry it), and
- the same address was not reported in the last `cooldown` seconds.

## Install

Marketplace → three dots → Custom repositories → `potat0man/home-assistant-ble-stranger`, category Integration → install → restart.

## Configuration

`configuration.yaml` (or a package):

```yaml
ble_stranger:
  outdoor_scanners:        # Bluetooth source address of each outdoor proxy
    - EC:DA:3B:C1:23:32
    - 84:FC:E6:38:7D:12
  rssi_min: -65            # default -65
  margin: 5                # default 5 dB
  cooldown: 600            # default 600 s, per address
  known_trackers:          # their current_address is skipped
    - device_tracker.private_ble_device_iphone
  known_addresses: []      # fixed addresses to skip
```

The source address of a proxy is the address in its Bluetooth config entry title (Settings → Devices & services → Bluetooth).

Set `rssi_min` above what your neighbours' devices read at the outdoor proxies, or they will trigger it.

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
- Phones rotate their address about every 15 minutes, so a device that stays outside is reported again after each rotation.
