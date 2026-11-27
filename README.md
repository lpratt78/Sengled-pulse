# Sengled Pulse — local control

Control Sengled Pulse BR30 light + JBL speaker bulbs (C01-BR30) without the
abandoned Sengled app or cloud. Works with **Pulse Link** sets (plug-in adapter + bulbs) and
master + satellite bulb sets. The Link is detected automatically and hidden; you get one light per bulb plus *All lights*. The protocol was reverse-engineered from the official Android app;
commands are verified byte-for-byte against its original code.

- **Web app (PWA):** https://lpratt78.github.io/Sengled-pulse/ — Chrome on Android, Chrome/Edge on Windows
- **Home Assistant integration:** `custom_components/sengled_pulse` (HACS custom repository or manual copy)

## Web app
1. Pair the **Pulse Link** (or the master bulb **C01-BR30** if you have no Link) in Android Bluetooth settings.
2. Open the link above in Chrome → menu → **Install app**.
3. **Connect** → pick the bulb. It reconnects automatically after the first time.

Uses Web Serial over Bluetooth RFCOMM (SPP). Not available on iPhone, Safari or Firefox.
If something doesn't respond: **Bluetooth log → Copy log**.

## Home Assistant
**HACS:** HACS → ⋮ → Custom repositories → `https://github.com/lpratt78/Sengled-pulse`, type *Integration* → install → restart.
**Manual:** copy `custom_components/sengled_pulse` into `config/custom_components/` and restart.

Pair the **Pulse Link** (or master bulb) with the HA host (HA OS: *Advanced SSH & Web Terminal*, protection mode off):
```
bluetoothctl
  power on
  scan on        # wait for "Pulse Link" (or C01-BR30), note the MAC
  scan off
  pair  XX:XX:XX:XX:XX:XX
  trust XX:XX:XX:XX:XX:XX
```
Then **Settings → Devices & services → Add integration → Sengled Pulse → Bluetooth**, enter the MAC.
RFCOMM channel is usually 1 (`sdptool browse <MAC>` → "Serial Port").

Entities: a light per bulb (`light.pulse_1`…`light.pulse_4`), an *All lights* group, *Speaker volume* (number) and *Speaker mute* (switch).

### TCP bridge (if HA can't open Bluetooth Classic sockets)
On a Linux box / Raspberry Pi near the bulbs:
```
sudo rfcomm bind 0 XX:XX:XX:XX:XX:XX 1
sudo apt install ser2net
# /etc/ser2net.yaml
connection: &pulse
  accepter: tcp,8888
  connector: serialdev,/dev/rfcomm0,115200n81,local
```
Choose *TCP serial bridge* in setup with that machine's IP and port 8888.

### One controller at a time
The bulb accepts a single serial connection. HA disconnects after 20 s idle by default
(Options → *Disconnect after idle*) so the web app can connect between polls.

### Debug
```yaml
logger:
  logs:
    custom_components.sengled_pulse: debug
```
`TX` / `RX` lines show every byte.

## Protocol
HDLC-style frames: `7E | src(4 LE) | dest(4 LE) | subsys | 0 | cmd | 0 | dev | 0 | params… | checksum | 0 | 7E`,
checksum = sum of bytes 1..len-4, `7D`/`7E` escaped as `7D 5D` / `7D 5E`. Dest `0` = master, `FFFFFFFF` = all.
See `pulse.js` / `custom_components/sengled_pulse/protocol.py`.
