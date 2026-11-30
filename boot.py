# Reusable MicroPython OTA Boot Guard (copy verbatim to any Pico W / Pico 2 W project).
#
# Rollback protocol:
#   - Before rebooting into a newly downloaded main.py, ota.py writes `ota_pending`.
#   - On the first boot after OTA, boot.py sees `ota_pending` (no `ota_tried`) and
#     writes `ota_tried`, then lets MicroPython execute the new main.py.
#   - Once main.py starts cleanly, it calls `ota.confirm_boot()`, which deletes both
#     `ota_pending` and `ota_tried`.
#   - If the new main.py crashes or fails to call `confirm_boot()` before the next
#     reset, boot.py sees BOTH `ota_pending` and `ota_tried` and automatically
#     restores `main.bak.py` -> `main.py`!
import os

_PENDING = "ota_pending"
_TRIED = "ota_tried"
_MAIN = "main.py"
_BACKUP = "main.bak.py"


def _exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


if _exists(_PENDING):
    if _exists(_TRIED):
        # Previous boot with new firmware failed before confirm_boot() -> rollback!
        print("OTA boot guard: new firmware failed to confirm, rolling back...")
        if _exists(_BACKUP):
            _remove(_MAIN)
            try:
                os.rename(_BACKUP, _MAIN)
                print("OTA boot guard: restored", _BACKUP, "->", _MAIN)
            except OSError as exc:
                print("OTA boot guard: rollback rename failed:", exc)
        _remove(_PENDING)
        _remove(_TRIED)
    else:
        # First boot attempt with new firmware: arm rollback guard
        try:
            with open(_TRIED, "w") as f:
                f.write("1")
        except OSError:
            pass
