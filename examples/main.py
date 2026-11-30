# Minimal starter template showing how to use `pico_wifi_ota` in any Pico W / Pico 2 W project.
import time
from pico_wifi_ota import FirestoreOTA, HoldButton, StatusLED, WifiManager, confirm_boot

# 1. Status LED (onboard + optional external panel LED on GP15) & Setup button (GP14 -> GND)
led = StatusLED(ext_pin=15)
setup_btn = HoldButton(pin_num=14, hold_ms=2000)
led.boot_flash(5)

# 2. If your project uses BLE, initialize BLE BEFORE starting Wi-Fi so the
#    shared CYW43439 radio comes up cleanly!
# ble = MyBLEApp()

# 3. Start multi-network Wi-Fi with automatic non-blocking AP captive portal fallback
wifi_mgr = WifiManager("wifi.json", ap_ssid="Pico-Setup")
wifi_mgr.start(force_portal=setup_btn.is_pressed())

# 4. Initialize Firestore OTA updater from the same wifi.json config
ota_updater = FirestoreOTA.from_wifi_config(wifi_mgr.config)

# 5. Confirm boot ONLY after your hardware/app has initialized cleanly (disarms rollback)
confirm_boot()
print("App running...")

while True:
    now = time.ticks_ms()

    # Hold setup button for 2s at any time to open the Wi-Fi setup portal
    if setup_btn.poll(now) and not wifi_mgr.portal_active:
        print("Launching Wi-Fi setup portal...")
        wifi_mgr.start_portal()

    wifi_mgr.poll(now)
    led.update(now, wifi_mgr.is_connecting, wifi_mgr.portal_active)
    ota_updater.poll(now, wifi_mgr.wlan)

    # --- Your project's non-blocking loop logic goes here ---

    time.sleep_ms(5)
