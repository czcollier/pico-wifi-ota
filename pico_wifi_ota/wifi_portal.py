# Reusable MicroPython Multi-Network Wi-Fi Manager & Captive Portal for Pico W / Pico 2 W.
#
# Copy verbatim into any MicroPython project (FBV pedalboard, doorbell, anemometer, etc.).
# Usage:
#   wifi_mgr = wifi_portal.WifiManager("wifi.json", ap_ssid="FBV-Setup")
#   wifi_mgr.start()
#   # in main loop:
#   wifi_mgr.poll(time.ticks_ms())
#   # read wifi_mgr.wlan, wifi_mgr.is_connected, wifi_mgr.portal_active, wifi_mgr.config

import gc
import json
import machine
import network
import socket
import time

_PORTAL_IP = "192.168.4.1"


def _html_escape(text):
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _url_decode(text):
    text = text.replace("+", " ")
    out = bytearray()
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "%" and i + 2 < n:
            try:
                out.append(int(text[i + 1 : i + 3], 16))
                i += 3
                continue
            except ValueError:
                pass
        out.extend(ch.encode("utf-8"))
        i += 1
    return out.decode("utf-8")


def _parse_form(body):
    params = {}
    for pair in body.split("&"):
        if "=" in pair:
            k, v = pair.split("=", 1)
            params[_url_decode(k)] = _url_decode(v)
    return params


def _build_dns_reply(req_bytes, ip_str):
    # Minimal DNS A-record response pointing any queried domain to ip_str (captive portal)
    if len(req_bytes) < 12:
        return None
    tx_id = req_bytes[:2]
    # Standard query response, no error, 1 question, 1 answer
    header = tx_id + b"\x81\x80\x00\x01\x00\x01\x00\x00\x00\x00"
    # Copy question section
    idx = 12
    n = len(req_bytes)
    while idx < n and req_bytes[idx] != 0:
        idx += 1 + req_bytes[idx]
    question_end = idx + 5  # null label + QTYPE (2) + QCLASS (2)
    if question_end > n:
        return None
    question = req_bytes[12:question_end]
    ip_bytes = bytes(int(part) for part in ip_str.split("."))
    # Pointer to name at offset 12 (0xC00C), Type A (1), Class IN (1), TTL 60s, RDLEN 4
    answer = b"\xc0\x0c\x00\x01\x00\x01\x00\x00\x00\x3c\x00\x04" + ip_bytes
    return header + question + answer


class WifiManager:
    """Manages multi-network STA Wi-Fi with automatic non-blocking AP captive portal fallback."""

    def __init__(
        self,
        wifi_path="wifi.json",
        ap_ssid="Pico-Setup",
        connect_timeout_ms=15000,
        portal_timeout_ms=180000,
        reconnect_interval_ms=30000,
        portal_on_boot_fail=True,
    ):
        self.wifi_path = wifi_path
        self.ap_ssid = ap_ssid
        self.connect_timeout_ms = int(connect_timeout_ms)
        self.portal_timeout_ms = int(portal_timeout_ms)
        self.reconnect_interval_ms = int(reconnect_interval_ms)
        self.portal_on_boot_fail = bool(portal_on_boot_fail)

        self.config = self._load_config()
        self.wlan = network.WLAN(network.STA_IF)
        self.ap = None
        self._http_sock = None
        self._dns_sock = None

        self.scanned_ssids = []
        self.state = "idle"  # idle | connecting | connected | portal | offline
        self._state_start_ms = time.ticks_ms()
        self._last_reconnect_ms = self._state_start_ms
        self._has_tried_portal = False
        self._pending_reboot_ms = 0

    def _load_config(self):
        try:
            with open(self.wifi_path, "r") as f:
                data = json.load(f)
        except Exception:
            data = {}

        # Normalize legacy single ssid/password into `networks` list
        networks = data.get("networks")
        if not isinstance(networks, list):
            networks = []
        legacy_ssid = data.get("ssid", "")
        legacy_pw = data.get("password", "")
        if legacy_ssid and "YOUR_WIFI" not in legacy_ssid:
            if not any(item.get("ssid") == legacy_ssid for item in networks):
                networks.insert(0, {"ssid": legacy_ssid, "password": legacy_pw})
        data["networks"] = networks
        return data

    def _save_config(self):
        try:
            with open(self.wifi_path, "w") as f:
                json.dump(self.config, f)
            return True
        except Exception as exc:
            print("Wi-Fi: failed saving", self.wifi_path, exc)
            return False

    @property
    def is_connected(self):
        return self.wlan.isconnected()

    @property
    def is_connecting(self):
        return self.state == "connecting"

    @property
    def portal_active(self):
        return self.state == "portal"

    def start(self, force_portal=False):
        """Scan nearby networks, connect to best saved network, or start setup portal."""
        self.wlan.active(True)
        time.sleep_ms(300)  # Let CYW43439 finish powering up before scanning
        self.scanned_ssids = self._scan_ssids()

        if force_portal:
            self._start_portal()
            return

        saved = self.config.get("networks", [])
        target = self._pick_network(saved, self.scanned_ssids)
        if target is None and saved:
            # Fallback to first saved network in case SSID is hidden
            target = saved[0]

        if target is None:
            print("Wi-Fi: no saved networks - starting setup portal")
            self._start_portal()
            return

        ssid = target.get("ssid", "")
        pw = target.get("password", "")
        print("Wi-Fi: connecting to", ssid)
        self.wlan.connect(ssid, pw)
        self.state = "connecting"
        self._state_start_ms = time.ticks_ms()

    def _scan_ssids(self):
        found = []
        seen = set()
        try:
            results = self.wlan.scan()
            # Sort strongest RSSI first (index 3 is rssi)
            results.sort(key=lambda r: r[3], reverse=True)
            for row in results:
                try:
                    name = row[0].decode("utf-8")
                except Exception:
                    continue
                if name and name not in seen:
                    seen.add(name)
                    found.append(name)
        except Exception as exc:
            print("Wi-Fi scan warning:", exc)
        return found[:20]

    def _pick_network(self, saved, visible):
        visible_set = set(visible)
        for net in saved:
            ssid = net.get("ssid", "")
            if ssid and ssid in visible_set:
                return net
        return None

    def start_portal(self):
        """Manually launch the setup AP captive portal at runtime (e.g. from a button)."""
        if self.state == "portal":
            return
        if not self.scanned_ssids:
            self.scanned_ssids = self._scan_ssids()
        self._start_portal()

    def _start_portal(self):
        print("Wi-Fi: starting setup AP:", self.ap_ssid, "at http://" + _PORTAL_IP)
        # Note: Do NOT call self.wlan.active(False) — on Pico W/2W that powers down
        # the shared CYW43439 chip and breaks concurrent BLE!
        try:
            self.wlan.disconnect()
        except Exception:
            pass

        self.ap = network.WLAN(network.AP_IF)
        self.ap.config(essid=self.ap_ssid, security=0)  # Open AP for quick phone setup
        self.ap.active(True)
        time.sleep_ms(300)

        try:
            self._http_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self._http_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self._http_sock.bind(("0.0.0.0", 80))
            self._http_sock.listen(2)
            self._http_sock.setblocking(False)
        except Exception as exc:
            print("Wi-Fi portal HTTP bind error:", exc)
            self._stop_portal()
            return

        try:
            self._dns_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self._dns_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self._dns_sock.bind(("0.0.0.0", 53))
            self._dns_sock.setblocking(False)
        except Exception as exc:
            print("Wi-Fi portal DNS bind warning:", exc)
            self._dns_sock = None

        self.state = "portal"
        self._state_start_ms = time.ticks_ms()

    def _stop_portal(self):
        for sock in (self._http_sock, self._dns_sock):
            if sock is not None:
                try:
                    sock.close()
                except Exception:
                    pass
        self._http_sock = None
        self._dns_sock = None
        if self.ap is not None:
            try:
                self.ap.active(False)
            except Exception:
                pass
            self.ap = None
        self.state = "offline"
        self._last_reconnect_ms = time.ticks_ms()
        print("Wi-Fi: setup portal closed (running offline)")
        gc.collect()

    def _connect_saved(self, now):
        """Scan for visible saved networks and initiate a non-blocking STA connect."""
        saved = self.config.get("networks", [])
        if not saved:
            self.state = "offline"
            self._last_reconnect_ms = now
            return False

        self.scanned_ssids = self._scan_ssids()
        target = self._pick_network(saved, self.scanned_ssids)
        if target is None:
            # Fallback to first saved network in case SSID is hidden
            target = saved[0]

        ssid = target.get("ssid", "")
        pw = target.get("password", "")
        if not ssid:
            self.state = "offline"
            self._last_reconnect_ms = now
            return False

        try:
            self.wlan.disconnect()
        except Exception:
            pass

        print("Wi-Fi: reconnecting to", ssid)
        self.wlan.connect(ssid, pw)
        self.state = "connecting"
        self._state_start_ms = now
        return True

    def poll(self, now):
        """Non-blocking tick; call from your main loop."""
        if self._pending_reboot_ms and time.ticks_diff(now, self._pending_reboot_ms) >= 0:
            print("Wi-Fi: rebooting to connect...")
            machine.reset()

        if self.state == "connecting":
            if self.wlan.isconnected():
                self.state = "connected"
                self._has_tried_portal = True
                # Disable CYW43439 Wi-Fi power-save mode to prevent idle dropouts
                try:
                    self.wlan.config(pm=0xA11140)
                except Exception:
                    pass
                print("Wi-Fi: connected! IP =", self.wlan.ifconfig()[0])
            elif time.ticks_diff(now, self._state_start_ms) >= self.connect_timeout_ms:
                if not self._has_tried_portal and self.portal_on_boot_fail:
                    self._has_tried_portal = True
                    print("Wi-Fi: connect timed out - starting setup portal")
                    self._start_portal()
                else:
                    try:
                        self.wlan.disconnect()
                    except Exception:
                        pass
                    self.state = "offline"
                    self._last_reconnect_ms = now
                    print("Wi-Fi: reconnect timed out - will retry in", self.reconnect_interval_ms // 1000, "s")

        elif self.state == "connected":
            if not self.wlan.isconnected():
                print("Wi-Fi: connection lost - attempting reconnect...")
                self._connect_saved(now)

        elif self.state == "offline":
            if (
                self.reconnect_interval_ms > 0
                and self.config.get("networks")
                and time.ticks_diff(now, self._last_reconnect_ms) >= self.reconnect_interval_ms
            ):
                self._connect_saved(now)

        elif self.state == "portal":
            self._poll_dns()
            self._poll_http()
            if (
                self.portal_timeout_ms > 0
                and self._pending_reboot_ms == 0
                and time.ticks_diff(now, self._state_start_ms) >= self.portal_timeout_ms
            ):
                self._stop_portal()

    def _poll_dns(self):
        if self._dns_sock is None:
            return
        try:
            req, addr = self._dns_sock.recvfrom(512)
            reply = _build_dns_reply(req, _PORTAL_IP)
            if reply is not None:
                self._dns_sock.sendto(reply, addr)
        except OSError:
            pass

    def _poll_http(self):
        if self._http_sock is None:
            return
        client = None
        try:
            client, _ = self._http_sock.accept()
            client.settimeout(1.0)
            raw = client.recv(2048)
            if not raw:
                return
            req = raw.decode("utf-8", "ignore")
            first_line = req.split("\r\n", 1)[0]
            parts = first_line.split(" ")
            method = parts[0] if len(parts) > 0 else "GET"
            path = parts[1] if len(parts) > 1 else "/"

            if method == "POST" and path.startswith("/save"):
                body = req.split("\r\n\r\n", 1)[1] if "\r\n\r\n" in req else ""
                self._handle_save(client, body)
            elif method == "POST" and path.startswith("/remove"):
                body = req.split("\r\n\r\n", 1)[1] if "\r\n\r\n" in req else ""
                self._handle_remove(client, body)
            elif path in ("/", "/index.html"):
                self._send_html(client, self._render_page())
            else:
                # Redirect captive-portal probes (/generate_204, /hotspot-detect.html, etc.)
                resp = (
                    "HTTP/1.1 302 Found\r\n"
                    "Location: http://" + _PORTAL_IP + "/\r\n"
                    "Connection: close\r\n\r\n"
                )
                client.sendall(resp.encode("utf-8"))
        except OSError:
            pass
        finally:
            if client is not None:
                try:
                    client.close()
                except Exception:
                    pass
            gc.collect()

    def _send_html(self, client, html):
        body = html.encode("utf-8")
        header = (
            "HTTP/1.1 200 OK\r\n"
            "Content-Type: text/html; charset=utf-8\r\n"
            "Content-Length: " + str(len(body)) + "\r\n"
            "Connection: close\r\n\r\n"
        )
        client.sendall(header.encode("utf-8") + body)

    def _handle_save(self, client, body):
        params = _parse_form(body)
        ssid = params.get("custom_ssid", "").strip() or params.get("ssid", "").strip()
        password = params.get("password", "")
        project_id = params.get("firebase_project_id", "").strip()
        device_token = params.get("device_token", "").strip()

        if project_id:
            self.config["firebase_project_id"] = project_id
        if device_token:
            self.config["device_token"] = device_token

        if not ssid:
            if project_id or device_token:
                self._save_config()
                self._send_html(client, self._render_page("Saved cloud settings!"))
            else:
                self._send_html(client, self._render_page("Please choose or enter a Wi-Fi name."))
            return

        networks = [n for n in self.config.get("networks", []) if n.get("ssid") != ssid]
        networks.insert(0, {"ssid": ssid, "password": password})
        self.config["networks"] = networks[:8]
        self.config["ssid"] = ssid
        self.config["password"] = password
        self._save_config()

        self._send_html(
            client,
            "<!doctype html><html><head><meta name=viewport content='width=device-width,initial-scale=1'>"
            "<style>body{font-family:system-ui,sans-serif;max-width:460px;margin:2rem auto;padding:1rem;background:#111;color:#eee}</style>"
            "</head><body><h2>Saved!</h2><p>Rebooting to connect to <b>"
            + _html_escape(ssid)
            + "</b>...</p></body></html>",
        )
        self._pending_reboot_ms = time.ticks_add(time.ticks_ms(), 800)

    def _handle_remove(self, client, body):
        params = _parse_form(body)
        target = params.get("ssid", "")
        networks = [n for n in self.config.get("networks", []) if n.get("ssid") != target]
        self.config["networks"] = networks
        if self.config.get("ssid") == target:
            self.config["ssid"] = networks[0]["ssid"] if networks else ""
            self.config["password"] = networks[0]["password"] if networks else ""
        self._save_config()
        self._send_html(client, self._render_page("Removed " + target))

    def _render_page(self, notice=""):
        options = ['<option value="">-- Select nearby Wi-Fi --</option>']
        for name in self.scanned_ssids:
            esc = _html_escape(name)
            options.append('<option value="' + esc + '">' + esc + "</option>")

        saved_rows = []
        for net in self.config.get("networks", []):
            esc = _html_escape(net.get("ssid", ""))
            if not esc:
                continue
            saved_rows.append(
                '<li><span>' + esc + '</span>'
                '<form method="POST" action="/remove" style="margin:0">'
                '<input type="hidden" name="ssid" value="' + esc + '">'
                '<button type="submit" class="rm">Remove</button></form></li>'
            )

        notice_html = (
            '<div class="msg">' + _html_escape(notice) + "</div>" if notice else ""
        )
        saved_html = (
            "<h3>Saved Networks</h3><ul>" + "".join(saved_rows) + "</ul>"
            if saved_rows
            else ""
        )

        cur_proj = _html_escape(self.config.get("firebase_project_id", ""))
        cur_tok = _html_escape(self.config.get("device_token", ""))
        cloud_open = "" if (cur_proj and cur_tok) else " open"

        return (
            "<!doctype html><html><head>"
            "<meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            "<title>" + _html_escape(self.ap_ssid) + "</title>"
            "<style>"
            "body{font-family:system-ui,sans-serif;max-width:460px;margin:1.5rem auto;padding:1rem;background:#12151c;color:#eef}"
            "label{display:block;font-size:.85rem;color:#9aa;margin-top:.8rem}"
            "select,input,button{width:100%;box-sizing:border-box;padding:.6rem;margin-top:.3rem;border-radius:8px;border:1px solid #334;background:#1c2230;color:#fff;font-size:1rem}"
            "button.primary{background:#e04836;border:none;font-weight:700;margin-top:1rem;cursor:pointer}"
            "button.rm{width:auto;padding:.3rem .6rem;font-size:.8rem;background:#2a3040}"
            "details{margin-top:1rem;padding:.6rem;border:1px solid #262d3d;border-radius:8px}summary{cursor:pointer;color:#9aa;font-size:.9rem}"
            "ul{list-style:none;padding:0}li{display:flex;justify-content:space-between;align-items:center;padding:.4rem 0;border-bottom:1px solid #262d3d}"
            ".msg{padding:.6rem;background:#1f3326;border:1px solid #3a6;border-radius:8px;margin-bottom:.8rem}"
            "</style></head><body>"
            "<h2>" + _html_escape(self.ap_ssid) + "</h2>"
            + notice_html
            + '<form method="POST" action="/save">'
            '<label for="ssid">Nearby Wi-Fi Network</label>'
            '<select id="ssid" name="ssid">' + "".join(options) + "</select>"
            '<label for="custom_ssid">Or enter hidden SSID manually</label>'
            '<input id="custom_ssid" name="custom_ssid" placeholder="Optional">'
            '<label for="password">Wi-Fi Password</label>'
            '<input id="password" name="password" type="password">'
            '<details' + cloud_open + '><summary>Cloud / Firebase Sync (optional)</summary>'
            '<label for="firebase_project_id">Firebase Project ID</label>'
            '<input id="firebase_project_id" name="firebase_project_id" value="' + cur_proj + '" placeholder="e.g. spyder-fbv-bt">'
            '<label for="device_token">Device Token</label>'
            '<input id="device_token" name="device_token" value="' + cur_tok + '" placeholder="Paste token from web UI">'
            "</details>"
            '<button type="submit" class="primary">Save &amp; Reboot</button>'
            "</form>"
            + saved_html
            + "</body></html>"
        )
