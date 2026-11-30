# pico-wifi-ota

Reusable **MicroPython Wi-Fi Captive Portal + Safe Firestore OTA Updater + Status LED/Button Kit** for Raspberry Pi **Pico W** and **Pico 2 W**.

Designed to be dropped into any Pico W / Pico 2 W project (MIDI controllers, doorbells, weather stations, sensors) with zero project-specific dependencies and full **BLE + Wi-Fi (CYW43439) coexistence**.

---

## What's Included

| File / Folder | Purpose |
| :--- | :--- |
| `boot.py` | Root OTA boot guard (automatically rolls back `main.bak.py -> main.py` if new firmware crashes before `confirm_boot()`) |
| `pico_wifi_ota/wifi_portal.py` | `WifiManager`: scans nearby networks, connects to best saved Wi-Fi in `wifi.json`, or starts a non-blocking captive portal AP (`192.168.4.1`, DNS + HTTP, 3-min auto-timeout) |
| `pico_wifi_ota/ota.py` | `FirestoreOTA` + `confirm_boot()`: polls `deviceFirmware/{deviceToken}`, verifies SHA-256 + `compile()` syntax check, atomically swaps `main.py`, and reboots |
| `pico_wifi_ota/status_ui.py` | `StatusLED` (onboard + optional external panel LED) and `HoldButton` (active-LOW boot-hold & runtime long-press detector) |
| `install.sh` | One-line installer to copy `boot.py` + `pico_wifi_ota/` into any project's `pico/` folder |
| `package.json` | MicroPython `mip` manifest for over-the-air package installation |
| `examples/` | Minimal `main.py` starter template and `wifi.example.json` |
| `firebase/` | Reusable Angular/TypeScript `FirmwareOtaService` + `firestore.rules.snippet` |

---

## Quick Start

### 1. Build & stage compiled `.mpy` binaries into a Pico project
Uses [`uv`](https://docs.astral.sh/uv/) (local `.venv`, zero global Python installs) + [`just`](https://github.com/casey/just):
```bash
# Compiles pico_wifi_ota/*.py -> dist/pico_wifi_ota/*.mpy via mpy-cross
# and stages them into <target>/lib/pico_wifi_ota/ (+ boot.py):
just stage ../spyder-fbv-bt/pico
```
In your consuming project, add `pico/lib/` and `pico/boot.py` to `.gitignore` so zero library source or binaries are duplicated in git—MicroPython automatically searches `/lib` on the Pico's `sys.path`!

*(Alternatively, once pushed to GitHub, update `YOUR_GITHUB_USER` in `package.json` and install directly on a Pico via `mpremote mip install github:<user>/pico-wifi-ota`.)*

### 2. Wire into your `main.py`
See [`examples/main.py`](examples/main.py):
```python
from pico_wifi_ota import FirestoreOTA, HoldButton, StatusLED, WifiManager, confirm_boot

led = StatusLED(ext_pin=15)
setup_btn = HoldButton(pin_num=14, hold_ms=2000)
led.boot_flash(5)

# Note: If your app uses BLE, initialize BLE BEFORE wifi_mgr.start()!
wifi_mgr = WifiManager("wifi.json", ap_ssid="MyDevice-Setup")
wifi_mgr.start(force_portal=setup_btn.is_pressed())
ota_updater = FirestoreOTA.from_wifi_config(wifi_mgr.config)

confirm_boot()
```

### 3. LED Status Patterns
* **5 rapid flashes:** Booting
* **500 ms slow blink:** Connecting to saved Wi-Fi network
* **200 ms fast blink:** Setup AP captive portal active (`http://192.168.4.1`)
* **60 ms blip every 5 s:** Running normally

---

## Pico 2 W (CYW43439) Notes
* Always initialize `bluetooth.BLE()` **before** `wifi_mgr.start()` so the shared radio initializes cleanly.
* Never call `wlan.active(False)` when switching from STA to AP mode (handled automatically inside `WifiManager`).
