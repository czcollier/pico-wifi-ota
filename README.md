# pico-wifi-ota

Reusable **MicroPython Wi-Fi Captive Portal + Safe Firestore OTA Updater + Status LED/Button Kit** for Raspberry Pi **Pico W** (RP2040) and **Pico 2 W** (RP2350).

Designed to drop into any Pico W / Pico 2 W project (MIDI controllers, doorbells, weather stations, sensor nodes) with **zero third-party MicroPython dependencies**, a ~14 KB compiled `.mpy` footprint (plus 1.7 KB `boot.py`), and full **BLE + Wi-Fi (CYW43439) coexistence**.

---

## Features

- **Multi-Network Wi-Fi & Non-Blocking Captive Portal (`WifiManager`):**
  - Scans nearby networks sorted by RSSI and connects to the strongest matching saved network (up to 8 stored in `wifi.json`, with hidden-SSID fallback).
  - Automatically disables CYW43439 Wi-Fi power-save mode (`pm=0xA11140`) on connect to prevent idle dropouts.
  - Reconnects automatically on dropped connections and retries periodically when offline (`reconnect_interval_ms=30000`).
  - Falls back to a non-blocking open setup AP (`192.168.4.1`, TCP port 80 HTTP server + UDP port 53 catch-all DNS + OS captive-portal probes) with a 3-minute auto-timeout (`portal_timeout_ms=180000`).
- **Crash-Safe Firestore OTA + Boot-Guard Rollback (`FirestoreOTA`, `confirm_boot`, `boot.py`):**
  - Polls `deviceFirmware/{deviceToken}` via Firestore REST v1 over HTTPS.
  - Verifies version monotonicity, UTF-8 SHA-256 hex digest, and `compile()` syntax before touching `main.py`.
  - Backs up the previous `main.py` to `main.bak.py`, arms rollback markers (`ota_pending` / `ota_tried`), and automatically restores `main.bak.py` on the next boot if new firmware crashes before `confirm_boot()`.
- **Non-Blocking Status UI (`StatusLED`, `HoldButton`):**
  - Drives the onboard Pico `"LED"`, an optional mirrored external GPIO LED, and/or a single addressable RGB LED (PL9823-F5 / APA106-F5 `"RGB"` or WS2812B `"GRB"` via `neopixel`).
  - Provides an active-LOW `HoldButton` (`Pin.PULL_UP`) supporting both boot-time portal forcing and runtime long-press triggers.
- **Companion Firebase & Angular Kit:**
  - Reference capability-token Firestore Security Rules ([firebase/firestore.rules.snippet](firebase/firestore.rules.snippet)) and a Signals-based Angular `FirmwareOtaService` ([firebase/firmware-ota.service.ts](firebase/firmware-ota.service.ts)).

---

## Repository Layout

| Path | Purpose |
| :--- | :--- |
| [`boot.py`](boot.py) | Root OTA rollback boot guard (must stay plain `.py` at Pico root, never `.mpy`) |
| [`pico_wifi_ota/__init__.py`](pico_wifi_ota/__init__.py) | Public API exports (`WifiManager`, `FirestoreOTA`, `confirm_boot`, `StatusLED`, `HoldButton`) |
| [`pico_wifi_ota/wifi_portal.py`](pico_wifi_ota/wifi_portal.py) | `WifiManager` STA/AP state machine, HTTP portal (`192.168.4.1`), DNS responder, `wifi.json` persistence |
| [`pico_wifi_ota/ota.py`](pico_wifi_ota/ota.py) | `FirestoreOTA` + `confirm_boot()` Firestore REST polling, SHA-256 + `compile()` verification, `main.py` swap |
| [`pico_wifi_ota/status_ui.py`](pico_wifi_ota/status_ui.py) | `StatusLED` (onboard, external GPIO, or NeoPixel RGB) and `HoldButton` |
| [`pico_wifi_ota_build/__init__.py`](pico_wifi_ota_build/__init__.py) | Host CLI (`pico-wifi-ota build` / `pico-wifi-ota stage <target>`) wrapping `mpy-cross -O2` |
| [`pyproject.toml`](pyproject.toml), [`justfile`](justfile) | Host `uv` + `just` packaging and build/stage recipes |
| [`package.json`](package.json) | MicroPython `mip` manifest for direct on-device installation (not an npm manifest) |
| [`examples/`](examples/) | Minimal [`main.py`](examples/main.py) starter template and [`wifi.example.json`](examples/wifi.example.json) |
| [`firebase/`](firebase/) | Angular [`FirmwareOtaService`](firebase/firmware-ota.service.ts) and [`firestore.rules.snippet`](firebase/firestore.rules.snippet) |

---

## Installation & Staging

### Option 1 (Recommended): Compile `.mpy` & Stage into a Project (`uv` + `just`)

Uses [`uv`](https://docs.astral.sh/uv/) (local `.venv`, no global Python installs) and [`just`](https://github.com/casey/just):

```bash
# Sync host tooling (mpy-cross, mpremote, micropython-rp2-stubs)
uv sync

# Compile pico_wifi_ota/*.py -> dist/pico_wifi_ota/*.mpy via mpy-cross -O2
# and stage them into <target>/lib/pico_wifi_ota/ (+ <target>/boot.py):
just stage ../my-pico-project/pico
```

You can also invoke the CLI directly via `uv run pico-wifi-ota stage ../my-pico-project/pico` (or add `pico-wifi-ota` as a dependency in your consuming project). In the consuming project, add `pico/lib/` and `pico/boot.py` to `.gitignore` — MicroPython automatically imports packages from `/lib` on `sys.path`.

### Option 2: Copy Compiled Modules Directly to an Attached Pico (`mpremote`)

```bash
just build
uv run mpremote mkdir :lib :lib/pico_wifi_ota
uv run mpremote cp dist/boot.py :boot.py
uv run mpremote cp -r dist/pico_wifi_ota :lib/
```

### Option 3: MicroPython `mip` Install

Update `YOUR_GITHUB_USER` in [`package.json`](package.json), then install directly onto a Pico over `mpremote` or on-device `mip`:

```bash
uv run mpremote mip install github:<user>/pico-wifi-ota
```

> **`.mpy` Bytecode Compatibility Note:** `mpy-cross` emits `.mpy` bytecode tied to MicroPython's `.mpy` ABI (e.g., `mpy-cross` 1.29.0 emits `.mpy` v6.3). Ensure the `mpy-cross` version in `.venv` matches the MicroPython firmware running on your Pico W / Pico 2 W, otherwise importing `.mpy` files will raise `ValueError: incompatible .mpy file`.

---

## Quick Start (`main.py`)

See [`examples/main.py`](examples/main.py) for the minimal starter template:

```python
import time
from pico_wifi_ota import FirestoreOTA, HoldButton, StatusLED, WifiManager, confirm_boot

# 1. Status LED & Setup button (GP14 -> GND)
led = StatusLED(ext_pin=15)
# Or use a single addressable RGB LED (e.g. PL9823-F5 / APA106-F5):
# led = StatusLED(rgb_pin=28, rgb_order="RGB", brightness=0.25)
setup_btn = HoldButton(pin_num=14, hold_ms=2000)
led.boot_flash()

# 2. If your app uses BLE, initialize BLE BEFORE wifi_mgr.start()
#    so the shared CYW43439 wireless chip comes up cleanly!
# ble = MyBLEApp()

# 3. Start multi-network Wi-Fi with automatic non-blocking captive portal fallback
wifi_mgr = WifiManager("wifi.json", ap_ssid="MyDevice-Setup")
wifi_mgr.start(force_portal=setup_btn.is_pressed())

# 4. Initialize Firestore OTA updater from the same wifi.json config
ota_updater = FirestoreOTA.from_wifi_config(wifi_mgr.config)

# 5. Confirm boot ONLY after hardware/app startup succeeds (disarms OTA rollback)
confirm_boot()

while True:
    now = time.ticks_ms()

    # Hold button for 2s at any time to open the Wi-Fi setup portal
    if setup_btn.poll(now) and not wifi_mgr.portal_active:
        wifi_mgr.start_portal()

    wifi_mgr.poll(now)
    led.update(
        now,
        wifi_connecting=wifi_mgr.is_connecting,
        portal_active=wifi_mgr.portal_active,
        offline=(wifi_mgr.state == "offline"),
    )
    ota_updater.poll(now, wifi_mgr.wlan, on_update=led.set_ota)

    # --- Your project's non-blocking loop logic goes here ---

    time.sleep_ms(5)
```

---

## Configuration (`wifi.json`)

Copy [`examples/wifi.example.json`](examples/wifi.example.json) to `wifi.json` on your Pico (or create it through the captive portal at `http://192.168.4.1`):

```json
{
  "networks": [
    {
      "ssid": "YOUR_HOME_WIFI_SSID",
      "password": "YOUR_HOME_WIFI_PASSWORD"
    }
  ],
  "firebase_project_id": "spyder-fbv-bt",
  "device_token": "PASTE_DEVICE_TOKEN_FROM_WEB_UI",
  "poll_interval_ms": 5000,
  "ota_poll_interval_ms": 15000
}
```

- **Saved networks:** Keeps up to 8 networks in `networks` (most recently saved first). Legacy top-level `ssid`/`password` fields are normalized on load (ignoring `"YOUR_WIFI"` placeholders) and mirrored on save.
- **OTA enablement:** OTA polling stays disabled cleanly if `urequests` is missing, `firebase_project_id` or `device_token` is empty, or `device_token` contains `"PASTE_"`.
- **Custom app keys preserved:** Extra keys in `wifi.json` (such as `poll_interval_ms`) are preserved intact whenever the captive portal saves updates.

---

## Status LED Patterns & Button Wiring

`StatusLED.update()` evaluates status flags in strict priority order:

| Priority | State / Call | RGB Color | Onboard / GPIO Pattern |
| :---: | :--- | :--- | :--- |
| — | `boot_flash(count=3, period_ms=400)` | Cool white/blue | 3 blocking slow flashes (400 ms on / 400 ms off) |
| 1 | `ota_active=True` / `set_ota(True)` | Cyan | Solid on |
| 2 | `portal_active=True` | Purple | 200 ms fast flash (`http://192.168.4.1` active) |
| 3 | `wifi_connecting=True` | Blue | 200 ms flash (connecting / reconnecting Wi-Fi) |
| 4 | `cloud_error=True` | Red | 300 ms flash (application cloud / auth error) |
| 5 | `offline=True` | Yellow / amber | 800 ms slow flash (offline, awaiting retry) |
| 6 | Healthy / idle | Green | 60 ms heartbeat blip every 5 s |

- **Addressable RGB LEDs:** `rgb_order="RGB"` is the default for 5 mm through-hole **PL9823-F5 / APA106-F5** LEDs; pass `rgb_order="GRB"` for **WS2812B**. `brightness` is clamped to `[0.02, 1.0]`. NeoPixel bus writes only occur when the scaled RGB value actually changes.
- **Hold Button (`HoldButton`):** Wire a momentary pushbutton between `pin_num` and `GND`. The pin is configured with `Pin.PULL_UP` (active-LOW). `is_pressed()` checks boot-time hold; `poll(now)` returns `True` once per continuous hold `>= hold_ms`.

---

## Safe Firestore OTA & Rollback Architecture

### 1. Boot-Guard Rollback Protocol (`boot.py` + `pico_wifi_ota/ota.py`)

1. **Verify before touching flash:** `FirestoreOTA.poll()` fetches `deviceFirmware/{deviceToken}` over HTTPS (`timeout=4`), frees parsed JSON, verifies `remote_ver > current_version`, checks the UTF-8 SHA-256 hex digest (when present), and syntax-checks the downloaded code with `compile(code_str, "main.new.py", "exec")`.
2. **Stage & arm:** Writes `main.new.py`, backs up `main.py` to `main.bak.py`, renames `main.new.py` to `main.py`, creates `ota_pending`, removes any stale `ota_tried`, saves `ota_state.json`, waits 200 ms, and calls `machine.reset()`.
3. **First boot after OTA:** `boot.py` sees `ota_pending` without `ota_tried`, creates `ota_tried`, and lets the new `main.py` execute.
4. **Healthy startup:** Your app calls `confirm_boot()` once initialization succeeds, deleting both `ota_pending` and `ota_tried`.
5. **Automatic rollback:** If the new `main.py` crashes or resets before calling `confirm_boot()`, the next boot sees **both** `ota_pending` and `ota_tried`, deletes the bad `main.py`, restores `main.bak.py -> main.py`, and clears both marker files.

### 2. Firestore Document Schema & Security Model

- **Document path:** `deviceFirmware/{deviceToken}`
- **Fields** (whitelisted in [`firebase/firestore.rules.snippet`](firebase/firestore.rules.snippet)):
  - `ownerUid` (`string`, `== request.auth.uid`, immutable on update)
  - `version` (`int >= 1`)
  - `sha256` (`string`, 64-char lowercase hex)
  - `filename` (`string`, 1..64 chars)
  - `code` (`string`, 1..262144 bytes / 256 KB max)
  - `updatedAt` (`int > 0`)
- **Capability-token security:** The Pico reads only its own single document via unauthenticated HTTPS REST `GET` using a high-entropy `deviceToken` (24–128 chars). `allow list` is strictly `false`, and only the authenticated `ownerUid` may create, update, or delete firmware documents.
- **Angular uploader:** Drop [`firebase/firmware-ota.service.ts`](firebase/firmware-ota.service.ts) (`FirmwareOtaService`) into an Angular + Firebase app to watch firmware state via Signals and upload new `main.py` builds with client-side SHA-256 hashing and version incrementing.

---

## API Reference

### `WifiManager` (`pico_wifi_ota/wifi_portal.py`)

```python
WifiManager(
    wifi_path="wifi.json",
    ap_ssid="Pico-Setup",
    connect_timeout_ms=15000,
    portal_timeout_ms=180000,
    reconnect_interval_ms=30000,
    portal_on_boot_fail=True,
)
```

- `start(force_portal=False)` — Enables `STA_IF`, scans nearby SSIDs, and connects to the best saved network or starts the setup portal.
- `start_portal()` — Manually opens the captive portal AP (`192.168.4.1`) at runtime.
- `poll(now)` — Non-blocking tick driven with `time.ticks_ms()`; handles connection timeouts, reconnect retries, DNS/HTTP portal traffic, and post-save reboot.
- Properties & attributes: `is_connected`, `is_connecting`, `portal_active`, `state` (`"idle" | "connecting" | "connected" | "portal" | "offline"`), `config`, `wlan`, `scanned_ssids`.

### `FirestoreOTA` & `confirm_boot` (`pico_wifi_ota/ota.py`)

```python
FirestoreOTA(
    project_id,
    device_token,
    collection="deviceFirmware",
    poll_interval_ms=15000,
)
```

- `FirestoreOTA.from_wifi_config(wifi_cfg, collection="deviceFirmware")` — Builds an updater from `WifiManager.config`.
- `poll(now, wlan, on_update=None)` — Non-blocking interval poll; invokes optional `on_update()` callback right before flashing/rebooting.
- `confirm_boot()` — Clears OTA rollback flags after successful startup.

### `StatusLED` & `HoldButton` (`pico_wifi_ota/status_ui.py`)

```python
StatusLED(
    ext_pin=None,
    onboard=True,
    rgb_pin=None,
    rgb_order="RGB",
    brightness=0.25,
)
```

- `boot_flash(count=3, period_ms=400)` — Blocking boot visual indicator.
- `set_ota(active=True)` — Sets immediate solid Cyan (or onboard LED ON) before blocking flash/reboot.
- `update(now, wifi_connecting=False, portal_active=False, offline=False, cloud_error=False, ota_active=False)` — Non-blocking LED state tick.

```python
HoldButton(pin_num, hold_ms=2000)
```

- `is_pressed()` — Returns `True` while held LOW.
- `poll(now)` — Returns `True` once per continuous hold `>= hold_ms`.

---

## Pico W / Pico 2 W (CYW43439) Hardware Notes

- **BLE + Wi-Fi order:** Always initialize `bluetooth.BLE()` **before** `wifi_mgr.start()` so the shared CYW43439 radio initializes cleanly.
- **Do not power down STA:** `WifiManager` uses `wlan.disconnect()` rather than `wlan.active(False)` when entering AP mode, because `active(False)` shuts down the shared radio and breaks concurrent BLE.
- **`boot.py` format:** Keep `boot.py` as plain `.py` at the root of Pico flash; MicroPython runs `boot.py` before `main.py` and before loading `/lib/*.mpy`.

---

## Development

```bash
uv sync                          # Create/sync .venv with mpy-cross, mpremote, rp2 stubs
just build                       # Compile pico_wifi_ota/*.py -> dist/pico_wifi_ota/*.mpy + boot.py
just stage <target_pico_dir>     # Build and stage .mpy files + boot.py into another project
just clean                       # Remove dist/
uv run mpremote devs             # List attached Pico W / Pico 2 W devices
uv run mpremote repl             # Open USB serial REPL
```
