# Reusable MicroPython OTA Firmware Updater for Pico W / Pico 2 W.
#
# Drop `boot.py` and `ota.py` into any MicroPython project and call:
#   1. `ota.confirm_boot()` once your app has initialized safely.
#   2. `updater = ota.FirestoreOTA.from_wifi_config(wifi_cfg)`
#   3. `updater.poll(time.ticks_ms(), wlan)` in your main loop.
#
# Firestore document schema at `deviceFirmware/{device_token}`:
#   { ownerUid, version (int), sha256 (64-char hex), filename, code (string), updatedAt (int) }

import binascii
import gc
import hashlib
import json
import machine
import os
import time

try:
    import urequests as requests
except ImportError:
    requests = None

_PENDING_FLAG = "ota_pending"
_TRIED_FLAG = "ota_tried"
_STATE_FILE = "ota_state.json"
_TEMP_MAIN = "main.new.py"
_BACKUP_MAIN = "main.bak.py"
_TARGET_MAIN = "main.py"


def _remove_silent(path):
    try:
        os.remove(path)
    except OSError:
        pass


def _exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


def confirm_boot():
    """Clear OTA rollback markers once main.py has booted cleanly."""
    was_pending = _exists(_PENDING_FLAG) or _exists(_TRIED_FLAG)
    _remove_silent(_PENDING_FLAG)
    _remove_silent(_TRIED_FLAG)
    if was_pending:
        print("OTA: new firmware boot confirmed!")


def _sha256_hex(data_bytes):
    digest = hashlib.sha256(data_bytes).digest()
    return binascii.hexlify(digest).decode("ascii").lower()


def _load_state():
    try:
        with open(_STATE_FILE, "r") as f:
            return json.load(f)
    except Exception:
        return {"version": 0, "sha256": ""}


def _save_state(version, sha256_str):
    try:
        with open(_STATE_FILE, "w") as f:
            json.dump({"version": version, "sha256": sha256_str}, f)
    except Exception as exc:
        print("OTA: failed saving state:", exc)


class FirestoreOTA:
    """Polls a Firestore `deviceFirmware/{device_token}` doc and applies safe OTA updates."""

    def __init__(
        self,
        project_id,
        device_token,
        collection="deviceFirmware",
        poll_interval_ms=15000,
    ):
        self.enabled = False
        self.url = None
        self.poll_ms = int(poll_interval_ms)
        self.last_poll_ms = 0

        state = _load_state()
        self.current_version = int(state.get("version", 0))
        self.current_sha256 = str(state.get("sha256", "")).lower()

        if requests is None or not project_id or not device_token or "PASTE_" in device_token:
            return

        self.url = (
            "https://firestore.googleapis.com/v1/projects/"
            + project_id
            + "/databases/(default)/documents/"
            + collection
            + "/"
            + device_token
        )
        self.enabled = True
        print("OTA updater enabled (current version=" + str(self.current_version) + ")")

    @classmethod
    def from_wifi_config(cls, wifi_cfg, collection="deviceFirmware"):
        if not wifi_cfg:
            return cls("", "", collection=collection)
        return cls(
            project_id=wifi_cfg.get("firebase_project_id", ""),
            device_token=wifi_cfg.get("device_token", ""),
            collection=collection,
            poll_interval_ms=wifi_cfg.get("ota_poll_interval_ms", 15000),
        )

    def poll(self, now, wlan, on_update=None):
        """Check for a newer firmware version; verifies, stages, and reboots if found."""
        if not self.enabled or requests is None or self.url is None:
            return False
        if wlan is None or not wlan.isconnected():
            return False
        if time.ticks_diff(now, self.last_poll_ms) < self.poll_ms:
            return False
        self.last_poll_ms = now

        gc.collect()
        resp = None
        try:
            resp = requests.get(self.url, timeout=4)
            if resp.status_code != 200:
                return False
            doc = resp.json()
            resp.close()
            resp = None

            fields = doc.get("fields", {})
            remote_ver = int(fields.get("version", {}).get("integerValue", 0))
            remote_sha = str(fields.get("sha256", {}).get("stringValue", "")).lower()
            if remote_ver <= self.current_version:
                return False

            code = fields.get("code", {}).get("stringValue", "")
            if not code:
                return False

            # Free parsed JSON dict before compiling/writing
            doc = None
            fields = None
            gc.collect()

            if on_update is not None:
                try:
                    on_update()
                except Exception:
                    pass

            return self._apply_update(remote_ver, remote_sha, code)
        except Exception as exc:
            print("OTA poll error:", exc)
            return False
        finally:
            if resp is not None:
                try:
                    resp.close()
                except Exception:
                    pass
            gc.collect()

    def _apply_update(self, version, expected_sha256, code_str):
        print("OTA: verifying v" + str(version) + " (" + str(len(code_str)) + " bytes)...")
        code_bytes = code_str.encode("utf-8")
        actual_sha = _sha256_hex(code_bytes)
        if expected_sha256 and actual_sha != expected_sha256:
            print("OTA: SHA-256 mismatch! Aborting update.")
            return False

        # Syntax-check before touching flash
        try:
            compile(code_str, _TEMP_MAIN, "exec")
        except SyntaxError as exc:
            print("OTA: SyntaxError in new firmware, aborting:", exc)
            return False

        # Stage to temporary file
        try:
            with open(_TEMP_MAIN, "wb") as f:
                f.write(code_bytes)
        except OSError as exc:
            print("OTA: failed writing temp file:", exc)
            _remove_silent(_TEMP_MAIN)
            return False

        # Atomic-ish swap with rollback guard
        _remove_silent(_BACKUP_MAIN)
        if _exists(_TARGET_MAIN):
            os.rename(_TARGET_MAIN, _BACKUP_MAIN)
        os.rename(_TEMP_MAIN, _TARGET_MAIN)

        with open(_PENDING_FLAG, "w") as f:
            f.write(str(version))
        _remove_silent(_TRIED_FLAG)
        _save_state(version, actual_sha)

        print("OTA: staged v" + str(version) + " - rebooting now!")
        time.sleep_ms(200)
        machine.reset()
        return True
