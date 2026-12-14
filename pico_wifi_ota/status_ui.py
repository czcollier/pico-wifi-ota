# Reusable MicroPython Status LED (onboard + optional external GPIO or addressable RGB NeoPixel)
# and Hold-Button helpers for Pico W / Pico 2 W.
#
# Usage (onboard / single-color):
#   led = StatusLED(ext_pin=15)
#   led.boot_flash()
#   led.update(now, wifi_connecting=..., portal_active=..., offline=..., cloud_error=...)
#
# Usage (5 mm through-hole addressable RGB LED, e.g. PL9823-F5 / APA106-F5 / Adafruit 1938):
#   led = StatusLED(rgb_pin=28, rgb_order="RGB", brightness=0.25)

from machine import Pin
import time

try:
    import neopixel
except ImportError:
    neopixel = None


# Base RGB colors (scaled by `brightness` when written)
_OFF = (0, 0, 0)
_BOOT = (180, 210, 255)      # Cool white/blue — booting
_CONNECTING = (0, 80, 255)   # Blue — connecting / reconnecting Wi-Fi
_PORTAL = (200, 0, 255)      # Purple/magenta — captive portal AP active
_NORMAL = (0, 255, 40)       # Green — normal healthy operation
_OFFLINE = (255, 160, 0)     # Yellow/amber — offline, waiting to retry Wi-Fi
_ERROR = (255, 0, 0)         # Red — cloud / auth error
_OTA = (0, 255, 255)         # Cyan — OTA firmware update in progress


class StatusLED:
    """Drives the onboard Pico W / 2 W LED, an optional mirrored GPIO LED,
    and/or an optional single addressable RGB LED (PL9823-F5 / APA106 / WS2812B)."""

    def __init__(
        self,
        ext_pin=None,
        onboard=True,
        rgb_pin=None,
        rgb_order="RGB",
        brightness=0.25,
    ):
        self._led = Pin("LED", Pin.OUT) if onboard else None
        self._ext = Pin(ext_pin, Pin.OUT) if ext_pin is not None else None
        self._rgb_order = str(rgb_order).upper()
        self._brightness = max(0.02, min(1.0, float(brightness)))
        self._np = None
        if rgb_pin is not None and neopixel is not None:
            self._np = neopixel.NeoPixel(Pin(rgb_pin, Pin.OUT), 1)

        self._state = False
        self._last_color = _OFF
        self._last_mode = None
        self._last_ms = time.ticks_ms()
        self._set(False, _OFF)

    def _scale_rgb(self, color):
        r = int(color[0] * self._brightness)
        g = int(color[1] * self._brightness)
        b = int(color[2] * self._brightness)
        if self._rgb_order == "GRB":
            return (g, r, b)
        return (r, g, b)

    def _set(self, on, color=_NORMAL):
        val = 1 if on else 0
        if self._led is not None:
            self._led.value(val)
        if self._ext is not None:
            self._ext.value(val)
        if self._np is not None:
            target = self._scale_rgb(color) if on else _OFF
            if target != self._last_color:
                self._np[0] = target
                self._np.write()
                self._last_color = target

    def boot_flash(self, count=3, period_ms=400):
        """Blocking visual startup confirmation (slow flash)."""
        for _ in range(count):
            self._set(True, _BOOT)
            time.sleep_ms(period_ms)
            self._set(False, _OFF)
            time.sleep_ms(period_ms)
        self._state = False
        self._last_mode = None
        self._last_ms = time.ticks_ms()

    def set_ota(self, active=True):
        """Immediately show solid Cyan (or onboard solid ON) during an OTA download/write."""
        self._state = bool(active)
        self._last_mode = "ota" if active else None
        self._set(self._state, _OTA if active else _OFF)
        self._last_ms = time.ticks_ms()

    def update(
        self,
        now,
        wifi_connecting=False,
        portal_active=False,
        offline=False,
        cloud_error=False,
        ota_active=False,
    ):
        """Non-blocking status indicator:
        - ota_active:      solid Cyan (OTA update in progress)
        - portal_active:   200 ms fast flash Purple (captive portal AP active)
        - wifi_connecting: 200 ms fast flash Blue (connecting / reconnecting Wi-Fi)
        - cloud_error:     300 ms flash Red (Wi-Fi up, Firebase/JWT error)
        - offline:         800 ms slow flash Yellow (waiting between Wi-Fi retries)
        - normal/healthy:  60 ms Green heartbeat blip every 5 seconds
        """
        if ota_active:
            if self._last_mode != "ota":
                self._last_mode = "ota"
                self._state = True
                self._set(True, _OTA)
            return

        if portal_active:
            mode, color, period = "portal", _PORTAL, 200
        elif wifi_connecting:
            mode, color, period = "connecting", _CONNECTING, 200
        elif cloud_error:
            mode, color, period = "error", _ERROR, 300
        elif offline:
            mode, color, period = "offline", _OFFLINE, 800
        else:
            mode, color, period = "normal", _NORMAL, 0

        if mode != self._last_mode:
            self._last_mode = mode
            self._state = True
            self._set(True, color)
            self._last_ms = now
            return

        elapsed = time.ticks_diff(now, self._last_ms)
        if mode == "normal":
            if self._state and elapsed >= 60:
                self._state = False
                self._set(False, _OFF)
            elif not self._state and elapsed >= 5000:
                self._state = True
                self._set(True, _NORMAL)
                self._last_ms = now
        else:
            if elapsed >= period:
                self._state = not self._state
                self._set(self._state, color)
                self._last_ms = now


class HoldButton:
    """Active-LOW momentary pushbutton with boot-hold check and non-blocking long-press trigger."""

    def __init__(self, pin_num, hold_ms=2000):
        self._pin = Pin(pin_num, Pin.IN, Pin.PULL_UP)
        self._hold_ms = int(hold_ms)
        self._down_ms = 0
        self._triggered = False

    def is_pressed(self):
        return self._pin.value() == 0

    def poll(self, now):
        """Returns True once per press when held continuously for `hold_ms`."""
        if self._pin.value() == 0:
            if self._down_ms == 0:
                self._down_ms = now
            elif not self._triggered and time.ticks_diff(now, self._down_ms) >= self._hold_ms:
                self._triggered = True
                return True
        else:
            self._down_ms = 0
            self._triggered = False
        return False
