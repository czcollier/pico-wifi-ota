# Reusable MicroPython Status LED + Hold-Button helpers for Pico W / Pico 2 W.
#
# Usage:
#   led = StatusLED(ext_pin=15)        # drives onboard "LED" + optional external GP15
#   led.boot_flash(5)
#   btn = HoldButton(pin_num=14, hold_ms=2000)
#   if btn.is_pressed(): ...           # e.g. force setup portal on boot
#   # in main loop:
#   if btn.poll(now): wifi_mgr.start_portal()
#   led.update(now, wifi_mgr.is_connecting, wifi_mgr.portal_active)

from machine import Pin
import time


class StatusLED:
    """Drives the onboard Pico W / 2 W LED and an optional mirrored external GPIO LED."""

    def __init__(self, ext_pin=None, onboard=True):
        self._led = Pin("LED", Pin.OUT) if onboard else None
        self._ext = Pin(ext_pin, Pin.OUT) if ext_pin is not None else None
        self._set(False)
        self._state = False
        self._last_ms = time.ticks_ms()

    def _set(self, on):
        val = 1 if on else 0
        if self._led is not None:
            self._led.value(val)
        if self._ext is not None:
            self._ext.value(val)

    def boot_flash(self, count=5, period_ms=100):
        """Blocking visual startup confirmation."""
        for _ in range(count):
            self._set(True)
            time.sleep_ms(period_ms)
            self._set(False)
            time.sleep_ms(period_ms)
        self._state = False
        self._last_ms = time.ticks_ms()

    def update(self, now, wifi_connecting=False, portal_active=False):
        """Non-blocking status blink:
        - portal_active:   200 ms fast blink (captive portal AP running)
        - wifi_connecting: 500 ms slow blink (connecting to Wi-Fi STA)
        - running/idle:    60 ms heartbeat blip every 5 seconds
        """
        if portal_active:
            if time.ticks_diff(now, self._last_ms) >= 200:
                self._state = not self._state
                self._set(self._state)
                self._last_ms = now
        elif wifi_connecting:
            if time.ticks_diff(now, self._last_ms) >= 500:
                self._state = not self._state
                self._set(self._state)
                self._last_ms = now
        else:
            elapsed = time.ticks_diff(now, self._last_ms)
            if self._state and elapsed >= 60:
                self._state = False
                self._set(False)
            elif not self._state and elapsed >= 5000:
                self._state = True
                self._set(True)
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
