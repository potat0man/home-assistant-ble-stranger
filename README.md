# BLE Stranger for Home Assistant

Fires a `ble_stranger_detected` event when an unknown Bluetooth LE device is heard close to your outdoor Bluetooth proxies, and louder there than on any indoor one. Use it to get a notification when someone you don't know approaches.

It uses the advertisements Home Assistant already collects from its Bluetooth proxies (ESPHome, Shelly) and adapters. You need at least one of them outside; indoor ones help to tell outside from inside. It creates no entities, only the event.

## Install

Requires Home Assistant 2025.10 or newer.

1. Open Marketplace (HACS before Home Assistant 2026.11) → three dots → Custom repositories.
2. Add `potat0man/home-assistant-ble-stranger` with category Integration, install it and restart Home Assistant.
3. Go to Settings → Devices & services → Add integration → **BLE Stranger**.

## Settings

Change them later with the gear icon on the integration's page. They apply at once, without a restart.

| Setting | Default | What it does |
| --- | --- | --- |
| Outdoor Bluetooth proxies | | The proxies that are outside. All others count as indoor. |
| Minimum signal strength | -65 dBm | Weaker devices are ignored. |
| Louder outside than inside by | 5 dB | How much louder an outdoor proxy must hear the device than every indoor proxy. |
| Cooldown per address | 600 s | An address is reported again only after it was gone for this long. |
| Known phones and watches | | [Private BLE Device](https://www.home-assistant.io/integrations/private_ble_device/) trackers to skip, whatever address they use at the moment. |
| Add devices heard nearby | | Pick from the devices Home Assistant hears right now. They are added to the list below with their broadcast name. |
| Known Bluetooth devices | | Devices with a fixed address to skip, each with a name of your choice. |

- **Your own phones and watches** change their address regularly, so adding them by address works only briefly. Add them to Private BLE Device first, then select them under Known phones and watches. The nearby list marks such devices "changes address".
- **Neighbours:** set the minimum signal strength above what their devices read at your outdoor proxies, or they will trigger it. Home Assistant's Bluetooth settings show the current values under Advertisements (Advertisement monitor in older versions).

## Event

| Field | Example | |
| --- | --- | --- |
| `address` | `D4:11:22:33:44:55` | |
| `rssi` | `-58` | Strongest outdoor signal, in dBm. |
| `indoor_rssi` | `-80` | Strongest indoor signal; `-127` means not heard inside. |
| `proxy` | `Porch` | The outdoor proxy that heard it loudest. |
| `name` | `Speaker` | Broadcast name, or `null`. Most phones don't send one. |
| `manufacturer_ids` | `[76]` | Bluetooth company IDs; 76 is Apple. |

```yaml
triggers:
  - trigger: event
    event_type: ble_stranger_detected
actions:
  - action: notify.notify
    data:
      title: Unknown Bluetooth device outside
      message: >-
        {{ trigger.event.data.name or 'Unnamed device' }}
        ({{ trigger.event.data.address }}), {{ trigger.event.data.rssi }} dBm
        at {{ trigger.event.data.proxy }}
```

To see events as they happen, listen to `ble_stranger_detected` in Tools → Events (Developer tools before Home Assistant 2026.8).

## How it works

Every 5 seconds it looks at what each proxy heard recently. A device is reported when all of these are true:

- An outdoor proxy heard it in the last 15 s, at the minimum signal strength or stronger.
- That is louder, by the set difference, than on every indoor proxy in the last 60 s. A device not heard inside at all passes.
- It is not a proxy, a known device or a known phone or watch.
- Its address did not meet these conditions during the cooldown. A device that stays is therefore reported once, also when Home Assistant restarts in between.

## Limits

- Only devices that advertise are seen. iPhones and Apple Watches do so nearly all the time; many Android phones don't.
- A stranger's phone that stays outside is reported again each time its address changes, about every 15 minutes.
- It can't tell direction or distance, only signal strength.

## Upgrading from YAML

Versions before 2026.12.16.2240 were set up in `configuration.yaml`. An existing `ble_stranger:` block is imported on the first start after the update. After that it is ignored, and a notice under Settings → Repairs asks you to remove it.

## Development

```bash
pip install pytest-homeassistant-custom-component  # needs Python 3.14
pip install $(python script/component_requirements.py)
pytest
```

To release, run the Release workflow with a version like `2026.12.25.0630`. It updates `manifest.json`, creates the tag, builds the ZIP and publishes the GitHub release.

## License

[MIT](LICENSE)
