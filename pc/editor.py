"""HotTap key editor - a Stream Deck-style window for hottap.json.

Left: the page tabs and the 4x3 key grid as the Palm shows it. Right: the actions; drag one onto a key
(or select a key and double-click an action). Bottom: the selected key's title, icon, settings and light.
Keys can be dragged onto each other to swap them. Every change is saved at once and the Palm updates
within a second.  Start: tray menu -> Configure keys, or `HotTap.exe --editor`.
"""
import copy
import json
import os
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from PIL import Image, ImageDraw, ImageFont, ImageTk

import hottap as H

# ---------- look ----------
BG, PANEL, FIELD, KEY, KEYB = "#1e1f22", "#2b2d31", "#383a40", "#000000", "#3a3c42"
TXT, DIM, ACCENT, LIT = "#f2f3f5", "#a0a4ab", "#3d8fff", "#ff9f1a"
KS, GAP = 96, 14                      # key size and gap in the grid, px

GLYPH = {"mic": 0xE720, "mute": 0xEC54, "rec": 0xE7C8, "web": 0xE774, "live": 0xE93E, "chat": 0xE8BD,
         "scene": 0xE8A9, "play": 0xE768, "next": 0xE893, "vol": 0xE767, "shot": 0xE924, "lock": 0xE72E,
         "term": 0xE756, "calc": 0xE8EF, "prev": 0xE892, "pause": 0xE769, "stop": 0xE71A, "vol-": 0xE993,
         "vol+": 0xE995, "star": 0xE734, "folder": 0xE838, "desk": 0xE7F4, "power": 0xE7E8, "cam": 0xE722,
         "replay": 0xE72C, "gear": 0xE713}
ICON_COL = {"rec": "#ff4d4d", "live": "#ff4d4d", "mute": "#ff4d4d", "power": "#ff4d4d", "term": "#3ddc84"}

# actions: (group, title, icon, do, lit)
ACTIONS = [
    ("Keyboard", "Hotkey", "gear", {"keys": "ctrl+c"}, ""),
    ("Media", "Play / Pause", "play", {"media": "play"}, ""),
    ("Media", "Next track", "next", {"media": "next"}, ""),
    ("Media", "Previous track", "prev", {"media": "prev"}, ""),
    ("Media", "Stop", "stop", {"media": "stop"}, ""),
    ("Media", "Mute", "vol", {"media": "mute"}, ""),
    ("Media", "Volume up", "vol+", {"media": "vol+"}, ""),
    ("Media", "Volume down", "vol-", {"media": "vol-"}, ""),
    ("System", "Open app / file / folder", "folder", {"run": ""}, ""),
    ("System", "Open website", "web", {"run": "https://"}, ""),
    ("System", "Lock PC", "lock", {"lock": True}, ""),
    ("OBS Studio", "Record", "rec", {"obs": "ToggleRecord"}, "rec"),
    ("OBS Studio", "Pause recording", "pause", {"obs": "ToggleRecordPause"}, ""),
    ("OBS Studio", "Stream", "live", {"obs": "ToggleStream"}, "live"),
    ("OBS Studio", "Virtual camera", "cam", {"obs": "ToggleVirtualCam"}, "vcam"),
    ("OBS Studio", "Save replay", "replay", {"obs": "SaveReplayBuffer"}, ""),
    ("OBS Studio", "Switch scene", "scene", {"obs": {"req": "SetCurrentProgramScene", "sceneName": "Scene"}}, "scene:Scene"),
    ("OBS Studio", "Mute input", "mute", {"obs": {"req": "ToggleInputMute", "inputName": "Mic/Aux"}}, "mute:Mic/Aux"),
]
MEDIA = ["play", "next", "prev", "stop", "mute", "vol+", "vol-"]
LIGHTS = {"": "None", "rec": "Recording", "live": "Streaming", "vcam": "Virtual camera",
          "scene:": "Scene is active", "mute:": "Input is muted"}
EMPTY = {"label": "", "icon": "", "do": {}}


def kind(do):
    """Action type of a key: keys / media / run / lock / obs-<request> / ''."""
    if "keys" in do:
        return "keys"
    if "media" in do:
        return "media"
    if "run" in do:
        return "run"
    if do.get("lock"):
        return "lock"
    if "obs" in do:
        o = do["obs"]
        return "obs-" + (o if isinstance(o, str) else o.get("req", ""))
    return ""


def describe(do):
    k = kind(do)
    if k == "keys":
        return "Hotkey " + do["keys"]
    if k == "media":
        return "Media: " + do["media"]
    if k == "run":
        return "Open " + (do["run"] or "...")
    if k == "lock":
        return "Lock PC"
    if k.startswith("obs-"):
        o = do["obs"]
        req = o if isinstance(o, str) else o.get("req", "")
        title = next((t for _g, t, _i, d, _l in ACTIONS if kind(d) == k), req)
        extra = "" if isinstance(o, str) else ": " + (o.get("sceneName") or o.get("inputName") or "")
        return "OBS " + title.lower() + extra
    return "No action"


class Icons:
    """Key faces drawn with the Segoe MDL2 / Fluent icon font (Windows 10/11)."""

    def __init__(self):
        fonts = os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "Fonts")
        self.font = None
        for f in ("segmdl2.ttf", "SegoeIcons.ttf"):
            try:
                self.font = ImageFont.truetype(os.path.join(fonts, f), 40)
                break
            except OSError:
                pass
        try:
            self.text = ImageFont.truetype(os.path.join(fonts, "segoeuib.ttf"), 13)
        except OSError:
            self.text = ImageFont.load_default()
        self.cache = {}

    def face(self, key, size=KS, selected=False, lit=False):
        sig = (key.get("icon"), key.get("label"), size, selected, lit)
        if sig in self.cache:
            return self.cache[sig]
        s = 3
        im = Image.new("RGBA", (size * s, size * s), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        empty = not key.get("label") and not key.get("icon") and not key.get("do")
        d.rounded_rectangle([2 * s, 2 * s, (size - 2) * s, (size - 2) * s], 14 * s,
                            fill="#151618" if empty else KEY,
                            outline=ACCENT if selected else (LIT if lit else KEYB), width=(3 if selected or lit else 2) * s)
        ic = key.get("icon")
        if ic in GLYPH and self.font:
            f = self.font.font_variant(size=int(size * (.42 if key.get("label") else .5) * s))
            ch = chr(GLYPH[ic])
            l, t, r, b = f.getbbox(ch)          # centre the glyph's real outline, not its font box
            cx, cy = size * s / 2, size * s * (.42 if key.get("label") else .5)
            d.text((cx - (l + r) / 2, cy - (t + b) / 2), ch, font=f, fill=ICON_COL.get(ic, "white"))
        if key.get("label"):
            f = self.text.font_variant(size=int(size * .14 * s))
            d.text((size * s / 2, size * s * .80), key["label"], font=f, fill="white", anchor="mm")
        if empty:
            d.text((size * s / 2, size * s / 2), "+", font=self.text.font_variant(size=24 * s), fill="#4a4d55", anchor="mm")
        img = ImageTk.PhotoImage(im.resize((size, size), Image.LANCZOS))
        self.cache[sig] = img
        return img


class Editor(tk.Tk):
    def __init__(self):
        try:                                   # sharp text on high-DPI screens
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
        super().__init__()
        self.title("HotTap - keys")
        self.configure(bg=BG)
        self.minsize(1000, 640)
        try:
            self.iconbitmap(H.palmlink.resource("icon.ico"))
        except tk.TclError:
            pass
        self.icons = Icons()
        self.load()
        self.page, self.sel = 0, None
        self.drag = None
        self._save_job = None
        self.style()
        self.build()
        self.refresh()

    # ---------- data ----------
    def load(self):
        try:
            with open(H.CFG, encoding="utf-8") as f:
                self.cfg = json.load(f)
            assert isinstance(self.cfg.get("pages"), list)
        except (OSError, ValueError, AssertionError):
            self.cfg = copy.deepcopy(H.DEFAULT)
        self.cfg.setdefault("obs", {"host": "127.0.0.1", "port": 4455, "password": ""})
        for p in self.cfg["pages"]:
            p.setdefault("keys", [])

    def keys(self):
        ks = self.cfg["pages"][self.page]["keys"]
        while len(ks) < 12:
            ks.append(copy.deepcopy(EMPTY))
        return ks

    def save_soon(self):
        """Save 0.4 s after the last change (typing does not write the file on every letter)."""
        if self._save_job:
            self.after_cancel(self._save_job)
        self._save_job = self.after(400, self.save)

    def save(self):
        self._save_job = None
        out = copy.deepcopy(self.cfg)
        for p in out["pages"]:
            ks = p["keys"]
            while ks and not (ks[-1].get("label") or ks[-1].get("icon") or ks[-1].get("do")):
                ks.pop()                         # trailing empty slots are not stored
        tmp = H.CFG + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
        os.replace(tmp, H.CFG)
        self.status.config(text="Saved - the Palm updates in a second")

    # ---------- layout ----------
    def style(self):
        st = ttk.Style(self)
        st.theme_use("clam")
        st.configure(".", background=BG, foreground=TXT, fieldbackground=FIELD, bordercolor=PANEL,
                     font=("Segoe UI", 10))
        st.configure("Panel.TFrame", background=PANEL)
        st.configure("TLabel", background=BG)
        st.configure("Panel.TLabel", background=PANEL)
        st.configure("Dim.TLabel", background=PANEL, foreground=DIM)
        st.configure("Head.TLabel", background=PANEL, font=("Segoe UI Semibold", 11))
        st.configure("TButton", background=FIELD, foreground=TXT, borderwidth=0, padding=(10, 5))
        st.map("TButton", background=[("active", "#4a4d55")])
        st.configure("Accent.TButton", background=ACCENT)
        st.map("Accent.TButton", background=[("active", "#5aa2ff")])
        st.configure("Tab.TButton", background=BG, foreground=DIM, padding=(14, 6))
        st.configure("TabOn.TButton", background=PANEL, foreground=TXT, padding=(14, 6))
        st.map("Tab.TButton", background=[("active", PANEL)])
        st.configure("TEntry", fieldbackground=FIELD, foreground=TXT, insertcolor=TXT, borderwidth=0, padding=5)
        st.configure("TCombobox", fieldbackground=FIELD, background=FIELD, foreground=TXT, arrowcolor=TXT, padding=4)
        st.map("TCombobox", fieldbackground=[("readonly", FIELD)], foreground=[("readonly", TXT)])
        self.option_add("*TCombobox*Listbox.background", FIELD)
        self.option_add("*TCombobox*Listbox.foreground", TXT)
        st.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=TXT, borderwidth=0, rowheight=28)
        st.map("Treeview", background=[("selected", ACCENT)])
        st.configure("Treeview.Heading", background=PANEL)

    def build(self):
        top = ttk.Frame(self)
        top.pack(fill="x", padx=16, pady=(12, 0))
        self.tabs = ttk.Frame(top)
        self.tabs.pack(side="left")
        ttk.Button(top, text="OBS connection...", command=self.obs_dialog).pack(side="right")

        body = ttk.Frame(self)
        body.pack(fill="both", expand=True, padx=16, pady=8)
        left = ttk.Frame(body, style="Panel.TFrame")
        left.pack(side="left", fill="both", expand=True)
        w, h = 4 * KS + 5 * GAP, 3 * KS + 4 * GAP
        self.grid_cv = tk.Canvas(left, width=w, height=h, bg=PANEL, highlightthickness=0)
        self.grid_cv.pack(pady=(18, 6))
        self.grid_cv.bind("<ButtonPress-1>", self.key_down)
        self.grid_cv.bind("<B1-Motion>", self.key_move)
        self.grid_cv.bind("<ButtonRelease-1>", self.key_up)
        self.grid_cv.bind("<Button-3>", self.key_menu)
        ttk.Label(left, text="Drag an action onto a key. Drag keys to swap them. Right-click a key for more.",
                  style="Dim.TLabel").pack()
        self.props = ttk.Frame(left, style="Panel.TFrame")
        self.props.pack(fill="x", padx=18, pady=14)

        right = ttk.Frame(body, style="Panel.TFrame", width=280)
        right.pack(side="right", fill="y", padx=(12, 0))
        right.pack_propagate(False)
        ttk.Label(right, text="Actions", style="Head.TLabel").pack(anchor="w", padx=12, pady=(12, 4))
        self.tree = ttk.Treeview(right, show="tree", selectmode="browse")
        self.tree.pack(fill="both", expand=True, padx=6, pady=(0, 8))
        self.act_img = {}
        groups = {}
        for i, (g, title, icon, _do, _lit) in enumerate(ACTIONS):
            if g not in groups:
                groups[g] = self.tree.insert("", "end", text=g, open=True)
            img = self.icons.face({"icon": icon}, 24)
            self.act_img[i] = img
            self.tree.insert(groups[g], "end", iid=f"a{i}", text="  " + title, image=img)
        self.tree.bind("<ButtonPress-1>", self.act_down)
        self.tree.bind("<B1-Motion>", self.act_move)
        self.tree.bind("<ButtonRelease-1>", self.act_up)
        self.tree.bind("<Double-1>", self.act_double)

        self.status = ttk.Label(self, text=f"Settings file: {H.CFG}", foreground=DIM)
        self.status.pack(anchor="w", padx=16, pady=(0, 10))
        self.ghost = None

    # ---------- page tabs ----------
    def draw_tabs(self):
        for w in self.tabs.winfo_children():
            w.destroy()
        for i, p in enumerate(self.cfg["pages"]):
            b = ttk.Button(self.tabs, text=p.get("name", "?"), style="TabOn.TButton" if i == self.page else "Tab.TButton",
                           command=lambda i=i: self.go_page(i))
            b.pack(side="left", padx=(0, 2))
            b.bind("<Double-1>", lambda _e, i=i: self.rename_page(i))
            b.bind("<Button-3>", lambda e, i=i: self.page_menu(e, i))
        if len(self.cfg["pages"]) < 8:
            ttk.Button(self.tabs, text="+", style="Tab.TButton", width=3, command=self.add_page).pack(side="left")

    def go_page(self, i):
        self.page, self.sel = i, None
        self.refresh()

    def add_page(self):
        name = simpledialog.askstring("New page", "Page name (up to 13 Latin letters):", parent=self)
        if name:
            self.cfg["pages"].append({"name": name[:13], "keys": []})
            self.page, self.sel = len(self.cfg["pages"]) - 1, None
            self.refresh()
            self.save_soon()

    def rename_page(self, i):
        name = simpledialog.askstring("Rename page", "Page name:", initialvalue=self.cfg["pages"][i].get("name", ""),
                                      parent=self)
        if name:
            self.cfg["pages"][i]["name"] = name[:13]
            self.refresh()
            self.save_soon()

    def page_menu(self, e, i):
        m = tk.Menu(self, tearoff=0, bg=PANEL, fg=TXT, activebackground=ACCENT)
        m.add_command(label="Rename...", command=lambda: self.rename_page(i))
        m.add_command(label="Move left", command=lambda: self.move_page(i, -1), state="normal" if i else "disabled")
        m.add_command(label="Move right", command=lambda: self.move_page(i, 1),
                      state="normal" if i < len(self.cfg["pages"]) - 1 else "disabled")
        m.add_separator()
        m.add_command(label="Delete page", command=lambda: self.del_page(i),
                      state="normal" if len(self.cfg["pages"]) > 1 else "disabled")
        m.tk_popup(e.x_root, e.y_root)

    def move_page(self, i, d):
        ps = self.cfg["pages"]
        ps[i], ps[i + d] = ps[i + d], ps[i]
        self.page = i + d
        self.refresh()
        self.save_soon()

    def del_page(self, i):
        if messagebox.askyesno("Delete page", f"Delete the page \"{self.cfg['pages'][i].get('name')}\"?", parent=self):
            del self.cfg["pages"][i]
            self.page, self.sel = max(0, min(self.page, len(self.cfg["pages"]) - 1)), None
            self.refresh()
            self.save_soon()

    # ---------- key grid ----------
    def cell(self, x, y):
        c, r = int((x - GAP) // (KS + GAP)), int((y - GAP) // (KS + GAP))
        if 0 <= c < 4 and 0 <= r < 3 and (x - GAP) % (KS + GAP) < KS and (y - GAP) % (KS + GAP) < KS:
            return r * 4 + c
        return None

    def draw_grid(self):
        cv = self.grid_cv
        cv.delete("all")
        for i, k in enumerate(self.keys()[:12]):
            x, y = GAP + (i % 4) * (KS + GAP), GAP + (i // 4) * (KS + GAP)
            cv.create_image(x, y, anchor="nw", image=self.icons.face(k, KS, i == self.sel), tags=f"k{i}")

    def key_down(self, e):
        i = self.cell(e.x, e.y)
        self.drag = ("key", i, e.x, e.y, False) if i is not None else None
        if i is not None:
            self.select(i)

    def key_move(self, e):
        if not self.drag or self.drag[0] != "key":
            return
        _t, i, x0, y0, moving = self.drag
        if not moving and abs(e.x - x0) + abs(e.y - y0) > 6:
            self.drag = ("key", i, x0, y0, True)
        if self.drag[4]:
            self.grid_cv.coords(f"k{i}", e.x - KS / 2, e.y - KS / 2)
            self.grid_cv.tag_raise(f"k{i}")

    def key_up(self, e):
        if self.drag and self.drag[0] == "key" and self.drag[4]:
            i, j = self.drag[1], self.cell(e.x, e.y)
            if j is not None and j != i:
                ks = self.keys()
                ks[i], ks[j] = ks[j], ks[i]
                self.sel = j
                self.save_soon()
            self.refresh()
        self.drag = None

    def key_menu(self, e):
        i = self.cell(e.x, e.y)
        if i is None:
            return
        self.select(i)
        m = tk.Menu(self, tearoff=0, bg=PANEL, fg=TXT, activebackground=ACCENT)
        m.add_command(label="Test on this PC", command=self.test_key)
        m.add_command(label="Copy", command=lambda: setattr(self, "clip", copy.deepcopy(self.keys()[i])))
        m.add_command(label="Paste", command=lambda: self.put(i, copy.deepcopy(self.clip)),
                      state="normal" if getattr(self, "clip", None) else "disabled")
        m.add_separator()
        m.add_command(label="Clear key", command=lambda: self.put(i, copy.deepcopy(EMPTY)))
        m.tk_popup(e.x_root, e.y_root)

    def put(self, i, key):
        self.keys()[i] = key
        self.select(i)
        self.save_soon()

    def select(self, i):
        self.sel = i
        self.draw_grid()
        self.draw_props()

    # ---------- actions: drag from the list onto a key ----------
    def act_down(self, e):
        iid = self.tree.identify_row(e.y)
        self.drag = ("act", int(iid[1:])) if iid.startswith("a") else None

    def act_move(self, e):
        if not self.drag or self.drag[0] != "act":
            return
        if self.ghost is None:
            _g, title, icon, _d, _l = ACTIONS[self.drag[1]]
            self.ghost = tk.Toplevel(self)
            self.ghost.overrideredirect(True)
            self.ghost.attributes("-alpha", 0.85)
            self.ghost_img = self.icons.face({"icon": icon, "label": title[:12]}, 72)
            tk.Label(self.ghost, image=self.ghost_img, bg=BG, bd=0).pack()
        self.ghost.geometry(f"+{e.x_root - 36}+{e.y_root - 36}")

    def act_up(self, e):
        if self.ghost is not None:
            self.ghost.destroy()
            self.ghost = None
            cv = self.grid_cv
            x, y = e.x_root - cv.winfo_rootx(), e.y_root - cv.winfo_rooty()
            i = self.cell(x, y)
            if i is not None and self.drag and self.drag[0] == "act":
                self.assign(i, self.drag[1])
        self.drag = None

    def act_double(self, e):
        iid = self.tree.identify_row(e.y)
        if iid.startswith("a") and self.sel is not None:
            self.assign(self.sel, int(iid[1:]))

    def assign(self, i, a):
        _g, title, icon, do, lit = ACTIONS[a]
        old = self.keys()[i]
        label = old.get("label") if old.get("do") or old.get("label") else ""
        self.keys()[i] = {"label": label or title[:13], "icon": icon, "do": copy.deepcopy(do), **({"lit": lit} if lit else {})}
        self.select(i)
        self.save_soon()

    # ---------- properties of the selected key ----------
    def draw_props(self):
        for w in self.props.winfo_children():
            w.destroy()
        if self.sel is None:
            ttk.Label(self.props, text="Select a key to edit it.", style="Dim.TLabel").pack(anchor="w")
            return
        k = self.keys()[self.sel]
        f = self.props
        f.columnconfigure(1, weight=1)
        ttk.Label(f, text=f"Key {self.sel + 1}:  {describe(k.get('do', {}))}", style="Head.TLabel").grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 8))
        row = 1

        def lab(text):
            ttk.Label(f, text=text, style="Panel.TLabel").grid(row=row, column=0, sticky="w", padx=(0, 10), pady=3)

        # title
        lab("Title")
        v = tk.StringVar(value=k.get("label", ""))
        ent = ttk.Entry(f, textvariable=v)
        ent.grid(row=row, column=1, sticky="ew", pady=3)
        warn = ttk.Label(f, text="", style="Dim.TLabel")
        warn.grid(row=row, column=2, sticky="w", padx=8)

        def on_title(*_):
            t = v.get()
            bad = len(t) > 13 or any(ord(c) > 255 for c in t)
            warn.config(text="max 13 Latin characters" if bad else "")
            k["label"] = t[:13]
            self.draw_grid()
            self.save_soon()
        v.trace_add("write", on_title)
        row += 1

        # icon
        lab("Icon")
        ib = ttk.Button(f, text=k.get("icon") or "choose...", command=lambda: self.icon_picker(k))
        ib.grid(row=row, column=1, sticky="w", pady=3)
        row += 1

        # action settings
        do = k.setdefault("do", {})
        kd = kind(do)
        if kd == "keys":
            lab("Hotkey")
            hv = tk.StringVar(value=do["keys"])
            he = ttk.Entry(f, textvariable=hv)
            he.grid(row=row, column=1, sticky="ew", pady=3)
            rec = ttk.Button(f, text="Record", command=lambda: self.record(he, hv, do))
            rec.grid(row=row, column=2, padx=8)
            hv.trace_add("write", lambda *_: (do.__setitem__("keys", hv.get().strip().lower()), self.save_soon()))
            row += 1
        elif kd == "media":
            lab("Media key")
            mv = tk.StringVar(value=do["media"])
            cb = ttk.Combobox(f, textvariable=mv, values=MEDIA, state="readonly", width=12)
            cb.grid(row=row, column=1, sticky="w", pady=3)
            cb.bind("<<ComboboxSelected>>", lambda _e: (do.__setitem__("media", mv.get()), self.save_soon()))
            row += 1
        elif kd == "run":
            lab("Open")
            rv = tk.StringVar(value=do["run"])
            ttk.Entry(f, textvariable=rv).grid(row=row, column=1, sticky="ew", pady=3)
            bf = ttk.Frame(f, style="Panel.TFrame")
            bf.grid(row=row, column=2, padx=8)
            ttk.Button(bf, text="File...", command=lambda: rv.set(filedialog.askopenfilename(parent=self) or rv.get())).pack(side="left")
            ttk.Button(bf, text="Folder...", command=lambda: rv.set(filedialog.askdirectory(parent=self) or rv.get())).pack(side="left", padx=4)
            rv.trace_add("write", lambda *_: (do.__setitem__("run", rv.get().replace("/", "\\") if ":" in rv.get()[:3] else rv.get()), self.save_soon()))
            row += 1
        elif kd.startswith("obs-") and isinstance(do["obs"], dict):
            o = do["obs"]
            field = "sceneName" if "sceneName" in o else "inputName" if "inputName" in o else None
            if field:
                lab("Scene" if field == "sceneName" else "Input")
                ov = tk.StringVar(value=o.get(field, ""))
                ttk.Entry(f, textvariable=ov).grid(row=row, column=1, sticky="ew", pady=3)

                def on_obs(*_):
                    o[field] = ov.get()
                    if k.get("lit", "").startswith(("scene:", "mute:")):
                        k["lit"] = k["lit"].split(":")[0] + ":" + ov.get()
                    self.save_soon()
                ov.trace_add("write", on_obs)
                row += 1
        elif not kd:
            ttk.Label(f, text="No action yet: drag one from the list on the right.", style="Dim.TLabel").grid(
                row=row, column=0, columnspan=3, sticky="w", pady=3)
            row += 1

        # light
        lab("Light up when")
        lit = k.get("lit", "")
        cur = next((v for p, v in LIGHTS.items() if p and lit.startswith(p) or p == lit), "None")
        lv = tk.StringVar(value=cur)
        lc = ttk.Combobox(f, textvariable=lv, values=list(LIGHTS.values()), state="readonly", width=18)
        lc.grid(row=row, column=1, sticky="w", pady=3)

        def on_light(_e=None):
            p = next(p for p, v in LIGHTS.items() if v == lv.get())
            if p in ("scene:", "mute:"):
                o = do.get("obs") if isinstance(do.get("obs"), dict) else {}
                name = o.get("sceneName" if p == "scene:" else "inputName") or simpledialog.askstring(
                    "Light", "OBS scene name:" if p == "scene:" else "OBS input (audio source) name:", parent=self) or ""
                p += name
            if p:
                k["lit"] = p
            else:
                k.pop("lit", None)
            self.save_soon()
        lc.bind("<<ComboboxSelected>>", on_light)
        ttk.Label(f, text="(OBS state)", style="Dim.TLabel").grid(row=row, column=2, sticky="w", padx=8)
        row += 1

        bar = ttk.Frame(f, style="Panel.TFrame")
        bar.grid(row=row, column=0, columnspan=3, sticky="w", pady=(10, 0))
        ttk.Button(bar, text="Test on this PC", command=self.test_key).pack(side="left")
        ttk.Button(bar, text="Clear key", command=lambda: self.put(self.sel, copy.deepcopy(EMPTY))).pack(side="left", padx=6)

    def record(self, entry, var, do):
        """Press the combination on the keyboard; Esc cancels."""
        entry.focus_set()
        var.set("press keys...")
        names = {"Control_L": "ctrl", "Control_R": "ctrl", "Shift_L": "shift", "Shift_R": "shift", "Alt_L": "alt",
                 "Alt_R": "alt", "Win_L": "win", "Win_R": "win", "Return": "enter", "Escape": "esc", "Prior": "pgup",
                 "Next": "pgdn", "Insert": "ins", "Delete": "del", "BackSpace": "backspace", "Print": "prtsc"}
        held = []

        def down(e):
            n = names.get(e.keysym, e.keysym.lower())
            if n == "esc" and not held:
                var.set(do["keys"])
                stop()
                return "break"
            if n not in held:
                held.append(n)
            mods = [m for m in ("ctrl", "shift", "alt", "win") if m in held]
            rest = [h for h in held if h not in mods]
            var.set("+".join(mods + rest))
            if rest:
                stop()
            return "break"

        def stop():
            entry.unbind("<KeyPress>")
            self.focus_set()
        entry.bind("<KeyPress>", down)

    def icon_picker(self, k):
        win = tk.Toplevel(self)
        win.title("Icon")
        win.configure(bg=PANEL)
        win.transient(self)
        win.grab_set()
        imgs = []
        for n, name in enumerate(H.ICONS[1:]):
            img = self.icons.face({"icon": name}, 56, selected=name == k.get("icon"))
            imgs.append(img)
            b = tk.Label(win, image=img, bg=PANEL, cursor="hand2")
            b.grid(row=n // 7, column=n % 7, padx=4, pady=4)
            b.bind("<Button-1>", lambda _e, name=name: (k.__setitem__("icon", name), win.destroy(), self.select(self.sel),
                                                         self.save_soon()))
        win.imgs = imgs
        tk.Button(win, text="No icon", bg=FIELD, fg=TXT, bd=0, padx=10, pady=4,
                  command=lambda: (k.__setitem__("icon", ""), win.destroy(), self.select(self.sel), self.save_soon())
                  ).grid(row=4, column=0, columnspan=7, pady=8)

    def test_key(self):
        if self.sel is None:
            return
        k = self.keys()[self.sel]
        tap = H.HotTap.__new__(H.HotTap)
        tap.log = lambda m: self.status.config(text=m)
        tap.pages = [{"name": "test", "keys": [k]}]
        tap.obs = H.Obs(self.cfg.get("obs", {}), tap.log)
        self.status.config(text="Testing in 1 second...")
        self.after(1000, lambda: threading.Thread(target=tap.press, args=(0, 0), daemon=True).start())

    def obs_dialog(self):
        o = self.cfg["obs"]
        win = tk.Toplevel(self)
        win.title("OBS connection")
        win.configure(bg=PANEL, padx=16, pady=14)
        win.transient(self)
        win.grab_set()
        vs = {}
        for r, (key, title) in enumerate((("host", "Host"), ("port", "Port"), ("password", "Password"))):
            ttk.Label(win, text=title, style="Panel.TLabel").grid(row=r, column=0, sticky="w", pady=4, padx=(0, 10))
            vs[key] = tk.StringVar(value=str(o.get(key, "")))
            ttk.Entry(win, textvariable=vs[key], width=28, show="*" if key == "password" else "").grid(row=r, column=1)
        ttk.Label(win, text="OBS: Tools -> WebSocket Server Settings -> Enable.\nThe password is stored as plain text.",
                  style="Dim.TLabel").grid(row=3, column=0, columnspan=2, sticky="w", pady=8)
        res = ttk.Label(win, text="", style="Panel.TLabel")
        res.grid(row=5, column=0, columnspan=2, sticky="w")

        def apply():
            o["host"] = vs["host"].get().strip() or "127.0.0.1"
            try:
                o["port"] = int(vs["port"].get())
            except ValueError:
                o["port"] = 4455
            o["password"] = vs["password"].get()
            self.save_soon()

        def test():
            apply()
            ob = H.Obs(o, lambda m: None)
            ok = ob.connect()
            v = ob.req("GetVersion") if ok else None
            ob.close()
            res.config(text=f"Connected: OBS {v.get('obsVersion')}" if v else "Could not connect (is OBS running, WebSocket on?)")
        bf = ttk.Frame(win, style="Panel.TFrame")
        bf.grid(row=4, column=0, columnspan=2, sticky="w")
        ttk.Button(bf, text="Test", command=test).pack(side="left")
        ttk.Button(bf, text="Save", style="Accent.TButton", command=lambda: (apply(), win.destroy())).pack(side="left", padx=6)

    def refresh(self):
        self.draw_tabs()
        self.draw_grid()
        self.draw_props()


def main():
    Editor().mainloop()


if __name__ == "__main__":
    main()
