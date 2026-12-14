# AGENTS.md

Guidance for coding agents working in `pico-wifi-ota` — a reusable MicroPython library for **Raspberry Pi Pico W (RP2040)** and **Pico 2 W (RP2350)** providing a multi-network Wi-Fi manager + non-blocking captive portal, safe Firestore REST OTA updater with boot-guard rollback, and non-blocking status LED / hold-button UI. Built with **zero third-party MicroPython dependencies** and full **BLE + Wi-Fi (CYW43439) coexistence**.

---

## 1. Repository Map & Runtime Boundaries

Keep MicroPython device code, host CPython build tooling, Angular web client code, and Firestore rules strictly separated:

| Path | Runtime | Role & Editing Rules |
| :--- | :--- | :--- |
| `boot.py` | **MicroPython (Pico root)** | Standalone OTA rollback boot guard. **Must stay plain `.py` (never `.mpy`)**, import only `os`, and never import `pico_wifi_ota`. |
| `pico_wifi_ota/__init__.py` | **MicroPython** | Public API re-exports (`WifiManager`, `FirestoreOTA`, `confirm_boot`, `StatusLED`, `HoldButton`), `__version__`, `__all__`. |
| `pico_wifi_ota/wifi_portal.py` | **MicroPython** | `WifiManager` STA/AP state machine, `192.168.4.1` HTTP portal (TCP 80) + DNS responder (UDP 53), `wifi.json` load/save. |
| `pico_wifi_ota/ota.py` | **MicroPython** | `FirestoreOTA` + `confirm_boot()`, Firestore REST v1 polling, SHA-256 + `compile()` verification, atomic-ish `main.py` swap. |
| `pico_wifi_ota/status_ui.py` | **MicroPython** | `StatusLED` (onboard `"LED"`, optional `ext_pin`, optional NeoPixel `rgb_pin`) and `HoldButton` (active-LOW `Pin.PULL_UP`). |
| `pico_wifi_ota_build/__init__.py` | **CPython >= 3.10 (host)** | `pico-wifi-ota` CLI (`build`, `stage <target>`) invoking `mpy-cross -O2`. |
| `pyproject.toml`, `uv.lock`, `justfile` | **Host tooling** | `uv` + `hatchling` packaging (`mpy-cross`, dev group: `mpremote`, `micropython-rp2-stubs`) and `just` recipes. |
| `package.json` | **MicroPython `mip`** | **NOT an npm manifest.** Never run `npm install` or commit `node_modules/`. Currently uses `YOUR_GITHUB_USER` placeholders. |
| `examples/main.py`, `examples/wifi.example.json` | **MicroPython / Config** | Minimal consumer starter template and `wifi.json` schema reference. |
| `firebase/firmware-ota.service.ts` | **Angular / TypeScript** | Companion Signals-based Firestore OTA uploader service (`@angular/core`, `firebase/firestore`). |
| `firebase/firestore.rules.snippet` | **Firestore Rules** | Reference security rules for `deviceFirmware/{deviceToken}` capability-token model. |
| `dist/` | **Generated (gitignored)** | Compiled `.mpy` artifacts + copied `boot.py`. Never edit manually; regenerate via `just build`. |

**Source-of-truth note:** `pico_wifi_ota/*.py` and `boot.py` are authoritative when `README.md` or `examples/main.py` lag behind (e.g., `README.md` still references a removed `install.sh` and older LED blink timings).

---

## 2. Dev Environment & Commands

Always use **`uv`** (never raw `pip`, `venv`, or system Python) and **`just`**:

- `uv sync` — Sync local `.venv` (includes `mpy-cross`, `mpremote`, `micropython-rp2-stubs`).
- `just build` (or `uv run pico-wifi-ota build`) — Compile `pico_wifi_ota/*.py` via `mpy-cross -O2` into `dist/pico_wifi_ota/*.mpy` and copy `boot.py` to `dist/boot.py`.
- `just stage <target_pico_dir>` (or `uv run pico-wifi-ota stage <dir>`) — Build and stage `.mpy` modules into `<target>/lib/pico_wifi_ota/` (deleting stale `*.py`/`*.mpy` first) plus `<target>/boot.py`.
- `just clean` — Delete `dist/`.
- `uv run mpremote devs` / `uv run mpremote cp ...` / `uv run mpremote repl` — Inspect and interact with an attached Pico W / Pico 2 W over USB serial.

**Bytecode ABI pitfall:** `mpy-cross` emits `.mpy` bytecode tied to MicroPython's `.mpy` ABI (e.g., `mpy-cross` 1.29.0 emits `.mpy` v6.3). Keep `mpy-cross` in `.venv` compatible with the MicroPython firmware on target Pico boards, or imports on-device will fail with `ValueError: incompatible .mpy file`.

---

## 3. MicroPython Device Coding Rules (`boot.py`, `pico_wifi_ota/*.py`, `examples/main.py`)

- **Strict MicroPython stdlib subset only:** Allowed built-ins are RP2 modules (`os`, `gc`, `json`, `time`, `machine`, `network`, `socket`, `hashlib`, `binascii`) plus optional guarded imports (`urequests`, `neopixel` wrapped in `try/except ImportError` with `None` fallback).
- **Forbidden in device code:** `typing` runtime annotations, `from __future__ import annotations`, `dataclasses`, `pathlib`, `enum`, `abc`, `urllib`, CPython `requests`, `os.path.exists` (use `os.stat()` inside `try/except OSError`), `time.monotonic()`, and `asyncio` (the library contract is synchronous cooperative polling).
- **Tick wraparound safety:** Always measure elapsed time with `time.ticks_diff(now, start) >= interval` and compute deadlines with `time.ticks_add(now, delta)`. Never subtract or compare raw `ticks_ms()` integers directly. Note that existing `HoldButton._down_ms` and `WifiManager._pending_reboot_ms` currently use `0` as an unset sentinel; avoid introducing new zero-sentinel bugs (prefer `None` for new timers).
- **Non-blocking cooperative loop contract:** `WifiManager.poll(now)`, `FirestoreOTA.poll(now, wlan, on_update=None)`, `StatusLED.update(now, ...)`, and `HoldButton.poll(now)` run inside a ~5 ms main loop:
  - Keep portal server sockets `setblocking(False)`, accepted HTTP client sockets bounded (`settimeout(1.0)`, `recv(2048)`), and OTA HTTPS requests bounded (`timeout=4`).
  - Always close accepted sockets and HTTP responses in `finally:` blocks.
  - Only `StatusLED.boot_flash()` and `WifiManager.start()` are intentionally blocking at startup.
- **RAM & GC discipline:** RP2040 has ~264 KB SRAM (RP2350 ~520 KB). Explicitly drop large parsed objects (`doc = None; fields = None`) and call `gc.collect()` around TLS/JSON OTA fetches and HTTP portal requests. Avoid redundant NeoPixel bus writes on every tick (only write when the target RGB tuple changes, as in `StatusLED._set`).
- **Zero-crash resilience:** Wrap hardware/network calls that vary across firmware versions or radio states in narrow `try/except` blocks; never allow portal, Wi-Fi, or OTA errors to crash the consuming app's main loop.

---

## 4. Hardware & Radio Invariants (Pico W / Pico 2 W — CYW43439)

### BLE + Wi-Fi Coexistence
- Consuming apps **must** initialize `bluetooth.BLE()` **before** `wifi_mgr.start()`.
- **NEVER call `self.wlan.active(False)`** when disconnecting STA or entering AP mode — on CYW43439 this powers down the shared wireless chip and kills BLE. Always use `self.wlan.disconnect()` instead.
- Preserve `self.wlan.config(pm=0xA11140)` upon STA connect (wrapped in `try/except`) to disable Wi-Fi power-save idle dropouts.
- Preserve the `time.sleep_ms(300)` radio settle delays after `self.wlan.active(True)` and `self.ap.active(True)`.

### `StatusLED` & `HoldButton` (`pico_wifi_ota/status_ui.py`)
- `StatusLED` drives onboard `Pin("LED", Pin.OUT)` (if `onboard=True`), optional `ext_pin`, and optional single addressable RGB LED on `rgb_pin` (`rgb_order="RGB"` default for PL9823-F5 / APA106-F5; `"GRB"` for WS2812B; `brightness` clamped to `[0.02, 1.0]`).
- `StatusLED.update()` priority order:
  1. `ota_active`: solid Cyan
  2. `portal_active`: 200 ms flash Purple
  3. `wifi_connecting`: 200 ms flash Blue
  4. `cloud_error`: 300 ms flash Red
  5. `offline`: 800 ms flash Yellow/amber
  6. normal: 60 ms Green heartbeat blip every 5000 ms
- `boot_flash(count=3, period_ms=400)` provides blocking startup feedback; `set_ota(active=True)` sets immediate solid Cyan before blocking flash writes/reboot.
- `HoldButton(pin_num, hold_ms=2000)` configures `Pin(pin_num, Pin.IN, Pin.PULL_UP)` (active-LOW). `poll(now)` returns `True` once per continuous hold `>= hold_ms`.

---

## 5. Cross-File Contracts & Schemas

### OTA Rollback State Machine (`boot.py` <-> `pico_wifi_ota/ota.py`)
Keep these exact filenames synchronized across both files: `ota_pending`, `ota_tried`, `ota_state.json`, `main.new.py`, `main.bak.py`, `main.py`.

1. **Verify & stage (`ota.py`):** Check `remote_ver > self.current_version`, verify UTF-8 SHA-256 hex digest (if `expected_sha256` is non-empty), and run `compile(code_str, "main.new.py", "exec")` before modifying `main.py`.
2. **Swap & arm (`ota.py`):** Write `main.new.py` -> remove `main.bak.py` -> rename `main.py` to `main.bak.py` -> rename `main.new.py` to `main.py` -> write `ota_pending` -> remove `ota_tried` -> save `ota_state.json` -> sleep 200 ms -> `machine.reset()`.
3. **First post-OTA boot (`boot.py`):** Sees `ota_pending` without `ota_tried` -> writes `ota_tried` and lets new `main.py` execute.
4. **Healthy startup (`main.py`):** Calls `confirm_boot()` -> deletes both `ota_pending` and `ota_tried`.
5. **Failed boot rollback (`boot.py`):** If new `main.py` resets/crashes before `confirm_boot()`, next boot sees **both** `ota_pending` and `ota_tried` -> removes `main.py`, renames `main.bak.py` to `main.py`, and deletes both marker files.

### Firestore OTA Schema & Security (`pico_wifi_ota/ota.py` <-> `firebase/`)
- **Document path:** `deviceFirmware/{deviceToken}` (device reads via unauthenticated Firestore REST v1 `GET`).
- **Exact fields** (strictly whitelisted by `hasOnly` in `firebase/firestore.rules.snippet`):
  - `ownerUid` (`string`, `== request.auth.uid`, immutable on update)
  - `version` (`int >= 1`)
  - `sha256` (`string`, 64-char lowercase hex `^[0-9a-f]{64}$`)
  - `filename` (`string`, 1..64 chars)
  - `code` (`string`, 1..262144 bytes / 256 KB max)
  - `updatedAt` (`int > 0`)
- **Security invariants:** Capability-token `allow get` requires `24 <= token.size() <= 128`; **`allow list` MUST remain `false`**; only authenticated `ownerUid` may create/update/delete. Device tokens empty or containing `"PASTE_"` disable OTA cleanly.
- When modifying Firestore Security Rules, audit carefully against `hasOnly`, `ownerUid` immutability, size limits, and `allow list: if false`.

### `wifi.json` Schema & Captive Portal (`pico_wifi_ota/wifi_portal.py` <-> `pico_wifi_ota/ota.py` <-> `examples/wifi.example.json`)
- **Library keys:** `networks` (`[{"ssid": str, "password": str}]`, capped at 8, newest first), legacy `ssid`/`password` (normalized on load ignoring `"YOUR_WIFI"`, mirrored on save), `firebase_project_id`, `device_token`, `ota_poll_interval_ms` (default `15000`).
- **Preserve unknown keys:** Consuming apps store custom keys (e.g., `poll_interval_ms`) in `wifi.json`; `_save_config()` dumps the full `self.config` dict — never rebuild a stripped dict.
- **Portal behavior:** Open AP (`security=0`) on `192.168.4.1`, DNS catch-all on UDP 53, HTTP 302 redirects on OS captive-portal probes (`/generate_204`, `/hotspot-detect.html`, etc.), `POST /save` and `POST /remove`, `_html_escape()` on all rendered user/SSID/config strings, and an 800 ms delayed reboot after saving Wi-Fi so the HTML response flushes before `machine.reset()`.
- **`WifiManager` transitions:** `idle` -> `connecting` -> `connected` (auto-reconnects on drop via `_connect_saved`), or on first boot timeout -> `portal` (once when `portal_on_boot_fail=True`) -> `offline` (after `portal_timeout_ms`, retrying saved networks every `reconnect_interval_ms`).

---

## 6. Public API & Change Synchronization Checklist

- **Adding a module to `pico_wifi_ota/`:** Update `pico_wifi_ota/__init__.py` (`__all__`), `package.json` (`urls`), and verify `pico_wifi_ota_build/__init__.py` picks it up via `PKG_DIR.glob("*.py")`.
- **Changing public signatures or defaults:** Update `examples/main.py` and `README.md` in the same change.
- **Bumping the package version:** Update all three files — `pyproject.toml` (`version`), `pico_wifi_ota/__init__.py` (`__version__`), and `package.json` (`version`).
- **Never commit runtime/device files or credentials:** `wifi.json`, `ota_state.json`, `ota_pending`, `ota_tried`, `main.bak.py`, `main.new.py`, `dist/`, and `.venv/` are gitignored.

---

## 7. Verification & Definition of Done

There is currently no `tests/` directory or CI linter configured in this repo. Before concluding any code change, run the applicable checks:

1. **Compile all library modules to `.mpy`** (verifies MicroPython syntax and compiler compatibility):
   ```bash
   just build
   ```
   Must exit `0` and print compiled `.mpy` byte sizes for every module in `pico_wifi_ota/` plus `boot.py`.

2. **Syntax-check plain `.py` files not compiled to `.mpy`:**
   ```bash
   uv run python -m py_compile boot.py examples/main.py pico_wifi_ota_build/__init__.py
   ```
   Must exit `0` with no output.

3. **Validate JSON manifests/examples** (whenever edited):
   ```bash
   uv run python -c "import json; [json.load(open(p)) for p in ('package.json', 'examples/wifi.example.json')]"
   ```

4. **Hardware-in-the-loop check** (when a Pico W / Pico 2 W is attached):
   Verify USB detection with `uv run mpremote devs` and smoke-test imports/behavior on the board.

5. **Adding host-side unit tests (when requested):** Place tests under `tests/`, mock `machine`, `network`, `socket`, `urequests`, `neopixel`, and `time.ticks_*`, and never introduce CPython-only imports or test hooks inside `pico_wifi_ota/`.
