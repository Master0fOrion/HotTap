"""HotTap for Windows - turns a Palm OS 5 handheld into a macro pad (like a Stream Deck).

The key layout and actions live in %APPDATA%\\HotTap\\hottap.json (created on first run, edit it by hand;
the Palm picks up changes within a second). Up to 8 pages of 12 keys.
A key's action ("do"):
  "keys":  "ctrl+shift+m"            - press a key combination
  "media": "play"|"next"|"prev"|"stop"|"mute"|"vol+"|"vol-"
  "run":   "calc.exe" | "https://..." | a file or folder
  "lock":  true                      - lock the PC
  "obs":   "ToggleRecord" | "ToggleStream" | "ToggleVirtualCam" | "SaveReplayBuffer"
           | {"req": "ToggleInputMute", "inputName": "Mic/Aux"} | {"req": "SetCurrentProgramScene", "sceneName": "BRB"}
Key light ("lit"): "rec" | "live" | "vcam" | "mute:<input>" | "scene:<scene>".
OBS: obs-websocket v5 (OBS 28+): Tools -> WebSocket Server Settings; port and password go into hottap.json.
Icons: see ICONS below.

  PC -> Palm  'Y' len(2) layout;  'Z' len(1) status (OBS state, lit keys, rec time, fps, cpu, scene)
  Palm -> PC  'X' page(1) key(1)
"""
import base64
import ctypes
import hashlib
import json
import os
import re
import socket
import struct
import sys
import time

import palmlink

SYNC = palmlink.SYNC
CFG = os.path.join(palmlink.app_dir("HotTap"), "hottap.json")

ICONS = ["", "mic", "mute", "rec", "web", "live", "chat", "scene", "play", "next", "vol", "shot", "lock", "term",
         "calc", "prev", "pause", "stop", "vol-", "vol+", "star", "folder", "desk", "power", "cam", "replay", "gear"]

DEFAULT = {
    "obs": {"host": "127.0.0.1", "port": 4455, "password": ""},
    "pages": [
        {"name": "Stream", "keys": [
            {"label": "Mic", "icon": "mute", "do": {"obs": {"req": "ToggleInputMute", "inputName": "Mic/Aux"}}, "lit": "mute:Mic/Aux"},
            {"label": "Record", "icon": "rec", "do": {"obs": "ToggleRecord"}, "lit": "rec"},
            {"label": "Live", "icon": "live", "do": {"obs": "ToggleStream"}, "lit": "live"},
            {"label": "Cam", "icon": "cam", "do": {"obs": "ToggleVirtualCam"}, "lit": "vcam"},
            {"label": "Scene 1", "icon": "scene", "do": {"obs": {"req": "SetCurrentProgramScene", "sceneName": "Scene"}}, "lit": "scene:Scene"},
            {"label": "Scene 2", "icon": "scene", "do": {"obs": {"req": "SetCurrentProgramScene", "sceneName": "Scene 2"}}, "lit": "scene:Scene 2"},
            {"label": "Scene 3", "icon": "scene", "do": {"obs": {"req": "SetCurrentProgramScene", "sceneName": "Scene 3"}}, "lit": "scene:Scene 3"},
            {"label": "BRB", "icon": "scene", "do": {"obs": {"req": "SetCurrentProgramScene", "sceneName": "BRB"}}, "lit": "scene:BRB"},
            {"label": "Replay", "icon": "replay", "do": {"obs": "SaveReplayBuffer"}},
            {"label": "Shot", "icon": "shot", "do": {"keys": "win+shift+s"}},
            {"label": "Play", "icon": "play", "do": {"media": "play"}},
            {"label": "Next", "icon": "next", "do": {"media": "next"}}]},
        {"name": "Media", "keys": [
            {"label": "Prev", "icon": "prev", "do": {"media": "prev"}},
            {"label": "Play", "icon": "play", "do": {"media": "play"}},
            {"label": "Next", "icon": "next", "do": {"media": "next"}},
            {"label": "Stop", "icon": "stop", "do": {"media": "stop"}},
            {"label": "Vol -", "icon": "vol-", "do": {"media": "vol-"}},
            {"label": "Vol +", "icon": "vol+", "do": {"media": "vol+"}},
            {"label": "Mute", "icon": "vol", "do": {"media": "mute"}},
            {"label": "Spotify", "icon": "star", "do": {"run": "spotify:"}}]},
        {"name": "Work", "keys": [
            {"label": "Terminal", "icon": "term", "do": {"run": "wt.exe"}},
            {"label": "Browser", "icon": "web", "do": {"run": "https://www.google.com"}},
            {"label": "Files", "icon": "folder", "do": {"keys": "win+e"}},
            {"label": "Calc", "icon": "calc", "do": {"run": "calc.exe"}},
            {"label": "Desk <", "icon": "desk", "do": {"keys": "ctrl+win+left"}},
            {"label": "Desk >", "icon": "desk", "do": {"keys": "ctrl+win+right"}},
            {"label": "Task Mgr", "icon": "gear", "do": {"keys": "ctrl+shift+esc"}},
            {"label": "Shot", "icon": "shot", "do": {"keys": "win+shift+s"}},
            {"label": "Mute mic", "icon": "mute", "do": {"keys": "ctrl+shift+m"}},
            {"label": "Lock PC", "icon": "lock", "do": {"lock": True}}]},
    ],
}

VK = {"ctrl": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "esc": 0x1B, "tab": 0x09, "enter": 0x0D,
      "space": 0x20, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "del": 0x2E, "delete": 0x2E,
      "home": 0x24, "end": 0x23, "pgup": 0x21, "pgdn": 0x22, "ins": 0x2D, "backspace": 0x08, "prtsc": 0x2C,
      "play": 0xB3, "next": 0xB0, "prev": 0xB1, "stop": 0xB2, "mute": 0xAD, "vol-": 0xAE, "vol+": 0xAF}
EXTENDED = {0x25, 0x26, 0x27, 0x28, 0x2E, 0x24, 0x23, 0x21, 0x22, 0x2D, 0x5B, 0xB3, 0xB0, 0xB1, 0xB2, 0xAD, 0xAE, 0xAF}


def vk(name):
    name = name.strip().lower()
    if name in VK:
        return VK[name]
    if len(name) == 1:
        return ord(name.upper())
    if name[0] == "f" and name[1:].isdigit():
        return 0x6F + int(name[1:])
    raise ValueError(f"unknown key {name!r}")


def press(combo):
    codes = [vk(k) for k in re.split(r"\+(?=.)", combo)]   # a trailing "+" is part of the name (vol+)
    ev = ctypes.windll.user32.keybd_event
    for c in codes:
        ev(c, 0, 1 if c in EXTENDED else 0, 0)
    for c in reversed(codes):
        ev(c, 0, (1 if c in EXTENDED else 0) | 2, 0)


# ---------- minimal obs-websocket v5 client (no extra libraries) ----------
class Obs:
    def __init__(self, cfg, log):
        self.cfg, self.log = cfg, log
        self.sock, self.next_try, self.rid = None, 0.0, 0

    def _send(self, obj):
        data = json.dumps(obj).encode()
        mask = os.urandom(4)
        n = len(data)
        hdr = b"\x81" + (bytes([0x80 | n]) if n < 126 else b"\xfe" + struct.pack(">H", n) if n < 65536
                         else b"\xff" + struct.pack(">Q", n))
        self.sock.sendall(hdr + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def _recvn(self, n):
        buf = b""
        while len(buf) < n:
            part = self.sock.recv(n - len(buf))
            if not part:
                raise OSError("OBS closed the connection")
            buf += part
        return buf

    def _recv(self):
        while True:
            b0, b1 = self._recvn(2)
            n = b1 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._recvn(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._recvn(8))[0]
            data = self._recvn(n)
            op = b0 & 0x0F
            if op == 8:
                raise OSError("OBS closed the connection")
            if op == 9:                                   # ping -> pong
                self.sock.sendall(b"\x8a\x80" + os.urandom(4))
                continue
            if op == 1:
                return json.loads(data)

    def connect(self):
        if self.sock or time.monotonic() < self.next_try:
            return self.sock is not None
        self.next_try = time.monotonic() + 5
        try:
            s = socket.create_connection((self.cfg.get("host", "127.0.0.1"), self.cfg.get("port", 4455)), timeout=0.5)
            key = base64.b64encode(os.urandom(16)).decode()
            s.sendall((f"GET / HTTP/1.1\r\nHost: localhost\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                       f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n"
                       f"Sec-WebSocket-Protocol: obswebsocket.json\r\n\r\n").encode())
            resp = b""
            while b"\r\n\r\n" not in resp:
                part = s.recv(1024)
                if not part:
                    raise OSError("no answer")
                resp += part
            if b" 101 " not in resp.split(b"\r\n")[0]:
                raise OSError(resp.split(b"\r\n")[0].decode("latin-1"))
            s.settimeout(2)
            self.sock = s
            hello = self._recv()["d"]
            ident = {"rpcVersion": 1, "eventSubscriptions": 0}
            auth = hello.get("authentication")
            if auth:
                pw = self.cfg.get("password", "")
                secret = base64.b64encode(hashlib.sha256((pw + auth["salt"]).encode()).digest()).decode()
                ident["authentication"] = base64.b64encode(
                    hashlib.sha256((secret + auth["challenge"]).encode()).digest()).decode()
            self._send({"op": 1, "d": ident})
            if self._recv().get("op") != 2:
                raise OSError("wrong password")
            self.log("OBS connected")
            return True
        except (OSError, ValueError, KeyError) as e:
            if self.sock:
                self.log(f"OBS: {e}")
            self.close()
            return False

    def close(self):
        if self.sock:
            try:
                self.sock.close()
            except OSError:
                pass
        self.sock = None

    def batch(self, reqs):
        """Several requests in one round trip (op 8 RequestBatch) -> list of responseData (None on failure)."""
        if not self.connect():
            return [None] * len(reqs)
        self.rid += 1
        rid = str(self.rid)
        try:
            self._send({"op": 8, "d": {"requestId": rid, "requests": [
                {"requestType": t, "requestData": d or {}} for t, d in reqs]}})
            while True:
                m = self._recv()
                if m.get("op") == 9 and m["d"].get("requestId") == rid:
                    res = m["d"].get("results", [])
                    return [(r.get("responseData") or {}) if r.get("requestStatus", {}).get("result") else None
                            for r in res] + [None] * (len(reqs) - len(res))
        except (OSError, ValueError, KeyError) as e:
            self.log(f"OBS: {e}")
            self.close()
            return [None] * len(reqs)

    def req(self, typ, data=None):
        if not self.connect():
            return None
        self.rid += 1
        rid = str(self.rid)
        try:
            self._send({"op": 6, "d": {"requestType": typ, "requestId": rid, "requestData": data or {}}})
            while True:
                m = self._recv()
                if m.get("op") == 7 and m["d"].get("requestId") == rid:
                    st = m["d"].get("requestStatus", {})
                    return m["d"].get("responseData", {}) if st.get("result") else None
        except (OSError, ValueError, KeyError) as e:
            self.log(f"OBS: {e}")
            self.close()
            return None


class HotTap:
    NAME, CREATOR, VER_MASK, VER_VAL = "HotTap", "PCht", 0xC0, 0x80

    def __init__(self):
        self.log = palmlink.Log(self.NAME)
        self.cfg_path = CFG
        if not os.path.exists(CFG):
            with open(CFG, "w", encoding="utf-8") as f:
                json.dump(DEFAULT, f, ensure_ascii=False, indent=1)
        self.mtime = 0
        self.load()
        self.obs = Obs(self.cfg.get("obs", {}), self.log)
        self.next_t = 0.0

    def load(self):
        try:
            self.mtime = os.path.getmtime(CFG)
            with open(CFG, encoding="utf-8") as f:
                self.cfg = json.load(f)
            self.pages = self.cfg["pages"][:8]
        except (OSError, ValueError, KeyError, TypeError) as e:
            self.log(f"error in hottap.json, using the default layout: {e}")
            self.cfg, self.pages = DEFAULT, DEFAULT["pages"]

    def changed(self):
        """hottap.json was edited: reload it (the layout is then sent again)."""
        try:
            if os.path.getmtime(CFG) != self.mtime:
                self.load()
                self.obs.close()
                self.obs.cfg = self.cfg.get("obs", {})
                return True
        except OSError:
            pass
        return False

    def layout_packet(self):
        def s(t):
            b = str(t).encode("latin-1", "replace")[:13]
            return bytes([len(b)]) + b
        body = bytes([len(self.pages)])
        for p in self.pages:
            keys = p.get("keys", [])[:12]
            body += s(p.get("name", "?")) + bytes([len(keys)])
            for k in keys:
                ic = k.get("icon", "")
                body += bytes([ICONS.index(ic) if ic in ICONS else 0]) + s(k.get("label", ""))
        return SYNC + b"Y" + struct.pack(">H", len(body)) + body

    def status_packet(self):
        o = self.obs
        flags, rec, fps, cpu, scene = 0, "", "", "", ""
        st = {"rec": False, "live": False, "vcam": False}
        mute = {}
        if o.connect():
            names = sorted({k.get("lit", "")[5:] for p in self.pages for k in p.get("keys", [])[:12]
                            if k.get("lit", "").startswith("mute:")})
            r, sr, vc, s, sc, *mr = o.batch(
                [("GetRecordStatus", None), ("GetStreamStatus", None), ("GetVirtualCamStatus", None),
                 ("GetStats", None), ("GetCurrentProgramScene", None)] +
                [("GetInputMute", {"inputName": n}) for n in names])
            r, s, sc = r or {}, s or {}, sc or {}
            st["rec"] = bool(r.get("outputActive"))
            tc = r.get("outputTimecode", "00:00:00")[:8]
            rec = tc[3:] if tc.startswith("00:") else tc
            st["live"] = bool((sr or {}).get("outputActive"))
            st["vcam"] = bool((vc or {}).get("outputActive"))
            fps = f"{s.get('activeFps', 0):.0f}"
            cpu = f"{s.get('cpuUsage', 0):.0f}%"
            scene = sc.get("currentProgramSceneName") or sc.get("sceneName") or ""
            mute = {n: bool((m or {}).get("inputMuted")) for n, m in zip(names, mr)}
            flags = 1 | (2 if st["rec"] else 0) | (4 if st["live"] else 0) | (8 if r.get("outputPaused") else 0)
        if not cpu:
            try:
                import psutil
                cpu = f"{psutil.cpu_percent():.0f}%"
            except ImportError:
                cpu = "-"
        masks = b""
        for p in self.pages:
            m = 0
            for i, k in enumerate(p.get("keys", [])[:12]):
                lit = k.get("lit", "")
                on = st.get(lit, False) or (flags and lit.startswith("scene:") and lit[6:] == scene) \
                    or (lit.startswith("mute:") and mute.get(lit[5:], False))
                if on:
                    m |= 1 << i
            masks += struct.pack(">H", m)

        def s(t):
            b = str(t).encode("latin-1", "replace")[:23]
            return bytes([len(b)]) + b
        body = bytes([flags, len(self.pages)]) + masks + s(rec) + s(fps) + s(cpu) + s(scene)
        return SYNC + b"Z" + bytes([len(body)]) + body

    def press(self, page, key):
        try:
            k = self.pages[page]["keys"][key]
        except (IndexError, KeyError):
            return
        act = k.get("do", {})
        self.log(f"{self.pages[page].get('name')} / {k.get('label')} -> {act}")
        try:
            if "keys" in act:
                press(act["keys"])
            elif "media" in act:
                press(act["media"])
            elif "run" in act:
                os.startfile(act["run"])
            elif act.get("lock"):
                ctypes.windll.user32.LockWorkStation()
            elif "obs" in act:
                a = act["obs"]
                if isinstance(a, str):
                    self.obs.req(a)
                else:
                    a = dict(a)
                    self.obs.req(a.pop("req"), a)
        except Exception as e:          # noqa: BLE001 - a bad action must not drop the link
            self.log(f"action failed: {e!r}")

    # ---- palmlink callbacks ----
    def on_connect(self, link):
        link.write(self.layout_packet())
        self.next_t = 0.0

    def on_packet(self, link, typ, body):
        if typ == "H":                      # app restarted or screen rotated
            link.write(self.layout_packet())
            self.next_t = 0.0
        elif typ == "X":
            self.press(body[0], body[1])
            self.next_t = time.monotonic() + 0.3      # refresh key lights soon

    def on_tick(self, link):
        now = time.monotonic()
        if now < self.next_t:
            return
        self.next_t = now + 1.0
        if self.changed():
            self.log("hottap.json changed: layout sent again")
            link.write(self.layout_packet())
        link.write(self.status_packet())


def open_editor():
    """The key editor runs as a separate process (its own window and Tk loop)."""
    import subprocess
    if getattr(sys, "frozen", False):
        cmd = [sys.executable, "--editor"]
    else:
        pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        cmd = [pyw if os.path.exists(pyw) else sys.executable, os.path.abspath(__file__), "--editor"]
    subprocess.Popen(cmd, close_fds=True)


if __name__ == "__main__":
    if "--editor" in sys.argv:
        import editor
        editor.main()
    else:
        import pystray
        palmlink.run(HotTap(), [pystray.MenuItem("Configure keys...", lambda: open_editor(), default=True)])
