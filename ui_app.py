"""Obsidian Launcher — modern dark UI (tkinter)."""

import os
import queue
import sys
import time
import threading
import subprocess
import tkinter as tk
from tkinter import ttk, messagebox
import tkinter.font as tkfont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import launcher as engine  # noqa: E402

# ---------------------------------------------------------------- palette

BG      = "#0a0d12"
BG_SIDEBAR = "#0d1117"
CARD    = "#131923"
CARD2   = "#1a2230"
CARD3   = "#202b3d"
BORDER  = "#243044"
TEXT    = "#e9eef6"
MUTED   = "#8b98a9"
DIM     = "#5b6779"
ACCENT  = "#3ddc84"
ACCENT_D = "#2fb56c"
ACCENT_TXT = "#052616"
SEL     = "#1d3a2b"
WARN    = "#f4b942"
ERR     = "#ef5350"
INFO    = "#4aa3ff"


def blend(c1, c2, t):
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def mkfont(size, bold=False):
    fam = "DejaVu Sans"
    try:
        fams = tkfont.families()
        for cand in ("Segoe UI", "SF Pro Text", "Ubuntu", "DejaVu Sans"):
            if cand in fams:
                fam = cand
                break
    except Exception:  # noqa: BLE001
        pass
    return (fam, size, "bold" if bold else "normal")


# ---------------------------------------------------------------- rounded button


class RButton(tk.Canvas):
    def __init__(self, master, text="", command=None, width=140, height=40, radius=12,
                 accent=False, bg=None, fg=None, font=None, enabled=True, pad_x=0):
        self._parent_bg = master["bg"] if isinstance(master, (tk.Frame, tk.Tk, tk.Toplevel, tk.Canvas)) else CARD
        super().__init__(master, width=width, height=height, bg=self._parent_bg,
                         highlightthickness=0, bd=0)
        self.cmd = command
        self.w_ = width
        self.h_ = height
        self.radius = radius
        self.accent = accent
        self.bg_n = (ACCENT if accent else (bg or CARD2))
        self.bg_h = (ACCENT_D if accent else blend(bg or CARD2, "#ffffff", 0.08))
        self.fg_n = (ACCENT_TXT if accent else (fg or TEXT))
        self.fg_h = (ACCENT_TXT if accent else (fg or TEXT))
        self.font = font or mkfont(10, bold=True)
        self.enabled = enabled
        self.label = text
        self.bind("<Button-1>", self._click)
        self.bind("<Enter>", lambda e: self._paint(True))
        self.bind("<Leave>", lambda e: self._paint(False))
        self._paint(False)

    def _round_pts(self, x0, y0, x1, y1, r):
        return [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1,
                x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0, x0 + r, y0]

    def _paint(self, hover):
        self.delete("all")
        if not self.enabled:
            fill, txt = blend(self.bg_n, "#000000", 0.35), DIM
        elif hover:
            fill, txt = self.bg_h, self.fg_h
        else:
            fill, txt = self.bg_n, self.fg_n
        self.create_polygon(self._round_pts(1, 1, self.w_ - 1, self.h_ - 1, self.radius),
                            fill=fill, outline="", smooth=True)
        self.create_text(self.w_ / 2, self.h_ / 2, text=self.label, fill=txt, font=self.font)

    def _click(self, _e=None):
        if self.enabled and self.cmd:
            self.cmd()

    def set_enabled(self, on):
        self.enabled = on
        self._paint(False)

    def set_text(self, t):
        self.label = t
        self._paint(False)


class GhostButton(RButton):
    """Small, quiet secondary button."""

    def __init__(self, master, text, command=None, width=120, height=30):
        super().__init__(master, text, command, width=width, height=height, radius=9,
                         bg=CARD2, fg=MUTED, font=mkfont(9, bold=False))
        self.fg_h = TEXT


# ---------------------------------------------------------------- misc widgets


class Card(tk.Frame):
    def __init__(self, master, pad=18, **kw):
        super().__init__(master, bg=kw.pop("bg", CARD), highlightthickness=1,
                         highlightbackground=BORDER, **kw)
        self.pad = pad


class Tile(Card):
    def __init__(self, master, title, value="", on_click=None):
        super().__init__(master, pad=12)
        self.title_lbl = tk.Label(self, text=title.upper(), bg=CARD, fg=MUTED,
                                  font=mkfont(8, bold=True))
        self.title_lbl.pack(anchor="w")
        self.value_lbl = tk.Label(self, text=value, bg=CARD, fg=TEXT,
                                  font=mkfont(10, bold=True), wraplength=170, justify="left")
        self.value_lbl.pack(anchor="w", pady=(3, 0))
        if on_click:
            for w in (self, self.title_lbl, self.value_lbl):
                w.bind("<Button-1>", lambda e: on_click())
                w.configure(cursor="hand2")

    def set_value(self, v):
        self.value_lbl.configure(text=v)


class Bar(tk.Canvas):
    """Rounded progress bar with indeterminate pulse mode."""

    def __init__(self, master, width=400, height=8):
        super().__init__(master, width=width, height=height, bg=CARD,
                         highlightthickness=0, bd=0)
        self.w_ = width
        self.frac = 0.0
        self.indet = False
        self._pos = 0.0
        self._dirn = 1
        self._job = None
        self._paint()

    def _paint(self):
        self.delete("all")
        h = self.winfo_height() or 8
        self.create_polygon(self._rp(0, 0, self.w_, h), fill=BORDER, outline="", smooth=True)
        if self.indet:
            w = self.w_ * 0.18
            x = self._pos * (self.w_ - w)
            self.create_polygon(self._rp(x, 0, x + w, h), fill=ACCENT, outline="", smooth=True)
        else:
            w = max(10, self.w_ * min(1.0, max(0.0, self.frac)))
            self.create_polygon(self._rp(0, 0, w, h), fill=ACCENT, outline="", smooth=True)

    @staticmethod
    def _rp(x0, y0, x1, y1):
        r = min(4, (y1 - y0) / 2)
        return [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1,
                x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0, x0 + r, y0]

    def set(self, frac=None):
        if frac is None:
            if not self.indet:
                self.indet = True
                self._animate()
        else:
            self.indet = False
            self.frac = frac
            self._paint()

    def _animate(self):
        if not self.indet:
            return
        self._pos += 0.02 * self._dirn
        if self._pos >= 1.0:
            self._pos = 1.0
            self._dirn = -1
        elif self._pos <= 0.0:
            self._pos = 0.0
            self._dirn = 1
        self._paint()
        self._job = self.after(16, self._animate)


class Dot(tk.Canvas):
    def __init__(self, master, color=ACCENT, d=9):
        super().__init__(master, width=d, height=d, bg=master["bg"], highlightthickness=0)
        self.create_oval(1, 1, d - 1, d - 1, fill=color, outline="")

    def set_color(self, color):
        ids = self.find_all()
        if ids:
            self.itemconfigure(ids[0], fill=color)


class Avatar(tk.Canvas):
    def __init__(self, master, name, d=34):
        super().__init__(master, width=d, height=d, bg=master["bg"], highlightthickness=0)
        colors = ["#3ddc84", "#4aa3ff", "#f4b942", "#ef5350", "#b388ff", "#4dd0e1", "#ff8a65"]
        idx = sum(ord(c) for c in name) % len(colors)
        col = colors[idx]
        self.create_oval(1, 1, d - 1, d - 1, fill=col, outline="")
        self.create_text(d / 2, d / 2, text=(name[:1] or "?").upper(),
                         fill="#08110b", font=mkfont(12, bold=True))

    def set_name(self, name):
        colors = ["#3ddc84", "#4aa3ff", "#f4b942", "#ef5350", "#b388ff", "#4dd0e1", "#ff8a65"]
        idx = sum(ord(c) for c in name) % len(colors)
        ids = self.find_all()
        self.itemconfigure(ids[0], fill=colors[idx])
        self.itemconfigure(ids[1], text=(name[:1] or "?").upper())


def make_entry(parent, width=None, font=None):
    e = tk.Entry(parent, bg=CARD2, fg=TEXT, insertbackground=TEXT, relief="flat",
                 highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT_D,
                 font=font or mkfont(10), width=width or 0)
    return e


def make_check(parent, text, var):
    return tk.Checkbutton(parent, text=text, variable=var, bg=CARD, fg=TEXT,
                          activebackground=CARD, activeforeground=TEXT, selectcolor=CARD2,
                          highlightthickness=0, bd=0, font=mkfont(10), anchor="w")


def make_radio(parent, text, var, value):
    return tk.Radiobutton(parent, text=text, variable=var, value=value, bg=CARD, fg=TEXT,
                          activebackground=CARD, activeforeground=TEXT, selectcolor=CARD2,
                          highlightthickness=0, bd=0, font=mkfont(10), anchor="w")


def draw_icon(canvas, kind, color, cx, cy, s=8):
    if kind == "play":
        canvas.create_polygon(cx - s * 0.5, cy - s * 0.8, cx - s * 0.5, cy + s * 0.8,
                              cx + s, cy, fill=color, outline="")
    elif kind == "grid":
        g = s * 0.9
        for dx, dy in ((-1, -1), (0.15, -1), (-1, 0.15), (0.15, 0.15)):
            canvas.create_rectangle(cx + dx * g, cy + dy * g, cx + dx * g + g * 0.8,
                                    cy + dy * g + g * 0.8, fill=color, outline="")
    elif kind == "gear":
        canvas.create_oval(cx - s * 0.75, cy - s * 0.75, cx + s * 0.75, cy + s * 0.75,
                           outline=color, width=2)
        import math
        for i in range(8):
            a = i * math.pi / 4
            canvas.create_line(cx + math.cos(a) * s * 0.75, cy + math.sin(a) * s * 0.75,
                               cx + math.cos(a) * s * 1.15, cy + math.sin(a) * s * 1.15,
                               fill=color, width=2)
    elif kind == "folder":
        canvas.create_rectangle(cx - s, cy - s * 0.55, cx + s, cy + s * 0.7,
                                fill=color, outline="")
        canvas.create_polygon(cx - s, cy - s * 0.55, cx - s * 0.5, cy - s,
                              cx - s * 0.1, cy - s * 0.55, fill=color, outline="")
    elif kind == "user":
        canvas.create_oval(cx - s * 0.4, cy - s, cx + s * 0.4, cy - s * 0.2, fill=color, outline="")
        canvas.create_arc(cx - s, cy + s * 0.9, cx + s, cy - s * 0.3, start=0, extent=180,
                          fill=color, outline="")


def make_block_icon(size=64):
    """Pixel-art grass block PhotoImage."""
    img = tk.PhotoImage(width=size, height=size)
    greens = ["#57a639", "#4f9c33", "#5fb03d", "#54a336", "#5fae3c", "#4c9a31"]
    browns = ["#7a5a3a", "#6d4f33", "#82613f", "#715236", "#7d5c3c", "#66492e"]
    row_colors = []
    for y in range(size):
        if y < size * 0.3:
            pool = greens
        elif y < size * 0.3 + 2:
            pool = browns
        else:
            pool = browns
        row_colors.append(pool)
    px = 0
    for y in range(size):
        row = []
        for x in range(size):
            seed = (x * 7 + y * 13 + px) % 997
            pool = row_colors[y]
            c = pool[seed % len(pool)]
            if y >= size * 0.3 and y < size * 0.3 + 2:
                c = greens[seed % len(greens)] if (x + y) % 3 else browns[0]
            row.append(c)
        img.put("{%s}" % " ".join(row), to=(0, y, size, y + 1))
    return img


# ---------------------------------------------------------------- sidebar widgets


class NavButton(tk.Canvas):
    HEIGHT = 44

    def __init__(self, master, text, icon, command, width=196):
        super().__init__(master, width=width, height=self.HEIGHT, bg=BG_SIDEBAR,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.text = text
        self.icon = icon
        self.command = command
        self.width_ = width
        self.active = False
        self.bind("<Button-1>", lambda e: command())
        self.bind("<Enter>", lambda e: self._paint(hover=True))
        self.bind("<Leave>", lambda e: self._paint())
        self._paint()

    def _paint(self, hover=False):
        self.delete("all")
        w, h, r = self.width_, self.HEIGHT, 10
        if self.active:
            fill = CARD3
        elif hover:
            fill = blend(BG_SIDEBAR, "#ffffff", 0.05)
        else:
            fill = BG_SIDEBAR
        if fill != BG_SIDEBAR:
            self.create_polygon(
                [10, 0, w - 10, 0, w, 0, w, 10, w, h - 10, w, h, w - 10, h, 10, h, 0, h, 0, h - 10,
                 0, 10, 0, 0, 10, 0], fill=fill, outline="", smooth=True)
        col = ACCENT if self.active else (TEXT if hover else MUTED)
        draw_icon(self, self.icon, col, 24, h / 2, s=7)
        self.create_text(42, h / 2, anchor="w", text=self.text,
                         fill=col if self.active else (TEXT if hover else MUTED),
                         font=mkfont(10, bold=self.active))

    def set_active(self, on):
        self.active = on
        self._paint()


# ---------------------------------------------------------------- dialogs


class DarkToplevel(tk.Toplevel):
    def __init__(self, master, title, w, h):
        super().__init__(master, bg=BG)
        self.title(title)
        self.transient(master)
        self.resizable(False, False)
        self.configure(bg=BG)
        try:
            self.attributes("-topmost", True)
        except Exception:  # noqa: BLE001
            pass
        self.geometry("%dx%d" % (w, h))
        self.update_idletasks()
        x = master.winfo_rootx() + (master.winfo_width() - w) // 2
        y = master.winfo_rooty() + (master.winfo_height() - h) // 2
        self.geometry("+%d+%d" % (x, y))
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)


def _dialog_head(dlg, title, subtitle=""):
    head = tk.Frame(dlg, bg=BG)
    head.grid(sticky="ew", padx=18, pady=(16, 6))
    tk.Label(head, text=title, bg=BG, fg=TEXT, font=mkfont(14, bold=True)).pack(anchor="w")
    if subtitle:
        tk.Label(head, text=subtitle, bg=BG, fg=MUTED, font=mkfont(9)).pack(anchor="w")


class NewInstallDialog(DarkToplevel):
    def __init__(self, app):
        super().__init__(app, "New Installation", 640, 560)
        self.app = app
        self.versions = []
        self.filtered = []
        _dialog_head(self, "New Installation", "Pick a Minecraft version to install (releases, snapshots, classics)")
        ctl = tk.Frame(self, bg=BG)
        ctl.grid(row=1, column=0, sticky="ew", padx=18)
        self.search = make_entry(ctl, font=mkfont(10))
        self.search.pack(side="left", fill="x", expand=True, ipady=6)
        self.search.bind("<KeyRelease>", lambda e: self._refresh())
        self.type_var = tk.StringVar(value="All")
        self.type_cb = ttk.Combobox(ctl, textvariable=self.type_var, state="readonly",
                                    width=12, style="Dark.TCombobox",
                                    values=["All", "Releases", "Snapshots", "Old"])
        self.type_cb.pack(side="left", padx=(8, 0))
        self.type_cb.bind("<<ComboboxSelected>>", lambda e: self._refresh())

        list_wrap = tk.Frame(self, bg=BORDER)
        list_wrap.grid(row=2, column=0, sticky="nsew", padx=18, pady=12)
        self.rowconfigure(2, weight=1)
        self.columnconfigure(0, weight=1)
        self.lb = tk.Listbox(list_wrap, bg=CARD, fg=TEXT, selectbackground=SEL,
                             selectforeground=ACCENT, highlightthickness=0, bd=0,
                             activestyle="none", font=("DejaVu Sans Mono", 10))
        sb = ttk.Scrollbar(list_wrap, orient="vertical", command=self.lb.yview,
                           style="Dark.Vertical.TScrollbar")
        self.lb.configure(yscrollcommand=sb.set)
        self.lb.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.lb.bind("<Double-Button-1>", lambda e: self._install())
        self.status_lbl = tk.Label(self, text="Loading version list...", bg=BG, fg=MUTED,
                                   font=mkfont(9))
        self.status_lbl.grid(row=3, column=0, sticky="w", padx=18)

        foot = tk.Frame(self, bg=BG)
        foot.grid(row=4, column=0, sticky="ew", padx=18, pady=14)
        tk.Label(foot, text="Profile name:", bg=BG, fg=MUTED, font=mkfont(10)).pack(side="left")
        self.name = make_entry(foot, width=24)
        self.name.pack(side="left", padx=8, ipady=5)
        RButton(foot, "Install", self._install, width=110, height=36, radius=10,
                accent=True).pack(side="right")
        GhostButton(foot, "Cancel", self.destroy, width=90).pack(side="right", padx=8)

        self._load_thread()

    def _load_thread(self):
        self._q = queue.Queue()
        threading.Thread(target=self._load_work, daemon=True).start()
        self.after(100, self._poll_load)

    def _load_work(self):
        try:
            versions = [(v["id"], v["type"]) for v in self.app.core.vm.versions()]
            self._q.put(("loaded", versions))
        except Exception as e:  # noqa: BLE001
            self._q.put(("error", str(e)))

    def _poll_load(self):
        try:
            while True:
                kind, payload = self._q.get_nowait()
                if kind == "loaded":
                    self._loaded(payload)
                elif kind == "error":
                    self.status_lbl.configure(text="Failed to load versions: %s" % payload, fg=ERR)
        except queue.Empty:
            pass
        if not self.versions:
            self.after(150, self._poll_load)

    def _loaded(self, versions):
        self.versions = versions
        self.status_lbl.configure(text="%d versions available" % len(versions))
        self._refresh()

    def _refresh(self):
        if not self.versions:
            return
        q = self.search.get().strip().lower()
        t = self.type_var.get()
        out = []
        for vid, vtype in self.versions:
            if q and q not in vid.lower():
                continue
            if t == "Releases" and vtype != "release":
                continue
            if t == "Snapshots" and vtype not in ("snapshot",):
                continue
            if t == "Old" and vtype not in ("old_alpha", "old_beta"):
                continue
            out.append((vid, vtype))
        self.filtered = out[:500]
        self.lb.delete(0, "end")
        for vid, vtype in self.filtered:
            tag = {"release": "release", "snapshot": "snapshot", "old_alpha": "alpha",
                   "old_beta": "beta"}.get(vtype, vtype)
            self.lb.insert("end", "%-28s %s" % (vid, tag))

    def _install(self):
        sel = self.lb.curselection()
        if not sel:
            self.status_lbl.configure(text="Select a version first.", fg=WARN)
            return
        vid, vtype = self.filtered[sel[0]]
        name = self.name.get().strip() or vid
        self.destroy()
        self.app.create_installation(name, vid, vtype)


class TaskDialog(DarkToplevel):
    """Modal progress dialog running a function in a worker thread."""

    def __init__(self, app, title, fn):
        super().__init__(app, title, 520, 170)
        self.fn = fn
        self.cancel_event = threading.Event()
        _dialog_head(self, title)
        self.msg = tk.Label(self, text="Starting...", bg=BG, fg=MUTED, font=mkfont(9),
                            wraplength=470, justify="left")
        self.msg.grid(row=1, column=0, sticky="ew", padx=18)
        self.bar = Bar(self, width=470)
        self.bar.set(None)
        self.bar.grid(row=2, column=0, pady=14, padx=18, sticky="ew")
        foot = tk.Frame(self, bg=BG)
        foot.grid(row=3, column=0, sticky="ew", padx=18, pady=(0, 14))
        self.cancel_btn = GhostButton(foot, "Cancel", self._cancel, width=100)
        self.cancel_btn.pack(side="right")
        self.ok = False
        self._q = queue.Queue()
        threading.Thread(target=self._work, daemon=True).start()
        self.after(100, self._poll)
        self.grab_set()

    def _work(self):
        def report(msg, *rest):
            self._q.put(("msg", msg))
        try:
            result = self.fn(report, self.cancel_event)
            self._q.put(("done", result))
        except engine.Cancelled:
            self._q.put(("cancelled", None))
        except Exception as e:  # noqa: BLE001
            self._q.put(("error", str(e)))

    def _cancel(self):
        self.cancel_event.set()
        self.msg.configure(text="Cancelling...")

    def _poll(self):
        try:
            while True:
                kind, payload = self._q.get_nowait()
                if kind == "msg":
                    self.msg.configure(text=payload)
                elif kind == "done":
                    self.ok = True
                    self.destroy()
                    return
                elif kind == "cancelled":
                    self.msg.configure(text="Cancelled.", fg=WARN)
                    self.cancel_btn.set_text("Close")
                    self.cancel_btn.cmd = self.destroy
                    self.ok = False
                    return
                elif kind == "error":
                    self.msg.configure(text="Failed: %s" % payload, fg=ERR)
                    self.cancel_btn.set_text("Close")
                    self.cancel_btn.cmd = self.destroy
                    self.ok = False
                    return
        except queue.Empty:
            pass
        self.after(100, self._poll)


class PromptDialog(DarkToplevel):
    """Simple text prompt with validation callback."""

    def __init__(self, app, title, label, initial="", on_ok=None):
        super().__init__(app, title, 420, 170)
        _dialog_head(self, title)
        tk.Label(self, text=label, bg=BG, fg=MUTED, font=mkfont(9)).grid(
            row=1, column=0, sticky="w", padx=18)
        self.entry = make_entry(self)
        self.entry.insert(0, initial)
        self.entry.grid(row=2, column=0, sticky="ew", padx=18, pady=10, ipady=6)
        foot = tk.Frame(self, bg=BG)
        foot.grid(row=3, column=0, sticky="ew", padx=18, pady=(0, 14))
        RButton(foot, "OK", self._ok, width=90, height=34, radius=10,
                accent=True).pack(side="right")
        GhostButton(foot, "Cancel", self.destroy, width=90).pack(side="right", padx=8)
        self.on_ok = on_ok
        self.entry.bind("<Return>", lambda e: self._ok())
        self.entry.focus_set()

    def _ok(self):
        val = self.entry.get().strip()
        if not val:
            return
        if self.on_ok:
            self.on_ok(val)
        self.destroy()


class ConfirmDialog(DarkToplevel):
    def __init__(self, app, title, text, on_yes, yes_label="Delete"):
        super().__init__(app, title, 440, 190)
        _dialog_head(self, title)
        tk.Label(self, text=text, bg=BG, fg=MUTED, font=mkfont(10), wraplength=380,
                 justify="left").grid(row=1, column=0, padx=18, sticky="w")
        foot = tk.Frame(self, bg=BG)
        foot.grid(row=3, column=0, sticky="ew", padx=18, pady=(14, 14))
        RButton(foot, yes_label, lambda: (self.destroy(), on_yes()), width=110, height=34,
                radius=10, bg=blend(ERR, "#000000", 0.0), fg="#ffffff").pack(side="right")
        GhostButton(foot, "Cancel", self.destroy, width=90).pack(side="right", padx=8)


class AccountsDialog(DarkToplevel):
    def __init__(self, app):
        super().__init__(app, "Accounts (Offline)", 480, 420)
        self.app = app
        _dialog_head(self, "Offline Accounts",
                     "Cracked/offline accounts are just usernames — pick any name to play.")
        wrap = tk.Frame(self, bg=BORDER)
        wrap.grid(row=1, column=0, sticky="nsew", padx=18, pady=10)
        self.rowconfigure(1, weight=1)
        self.columnconfigure(0, weight=1)
        self.lb = tk.Listbox(wrap, bg=CARD, fg=TEXT, selectbackground=SEL,
                             selectforeground=ACCENT, highlightthickness=0, bd=0,
                             activestyle="none", font=mkfont(10))
        self.lb.pack(side="left", fill="both", expand=True)
        self._reload()

        add_row = tk.Frame(self, bg=BG)
        add_row.grid(row=2, column=0, sticky="ew", padx=18)
        self.entry = make_entry(add_row)
        self.entry.pack(side="left", fill="x", expand=True, ipady=6)
        self.entry.bind("<Return>", lambda e: self._add())
        RButton(add_row, "Add", self._add, width=90, height=36, radius=10,
                accent=True).pack(side="left", padx=(8, 0))

        foot = tk.Frame(self, bg=BG)
        foot.grid(row=3, column=0, sticky="ew", padx=18, pady=14)
        GhostButton(foot, "Use Selected", self._use, width=120).pack(side="left")
        GhostButton(foot, "Remove Selected", self._remove, width=130).pack(side="left", padx=8)
        RButton(foot, "Done", self.destroy, width=90, height=30, radius=9,
                accent=True).pack(side="right")
        self.entry.focus_set()

    def _reload(self):
        self.lb.delete(0, "end")
        accs = self.app.settings["accounts"]
        for i, a in enumerate(accs):
            mark = " ●" if i == self.app.settings["active_account"] else ""
            self.lb.insert("end", "%s%s" % (a["name"], mark))
        self.app.refresh_account_chip()

    def _add(self):
        name = self.entry.get().strip()
        if not name:
            return
        if any(a["name"].lower() == name.lower() for a in self.app.settings["accounts"]):
            return
        self.app.settings["accounts"].append(engine.new_account(name))
        self.app.settings["active_account"] = len(self.app.settings["accounts"]) - 1
        self.app.settings.save()
        self.entry.delete(0, "end")
        self._reload()

    def _use(self):
        sel = self.lb.curselection()
        if sel:
            self.app.settings["active_account"] = sel[0]
            self.app.settings.save()
            self._reload()

    def _remove(self):
        sel = self.lb.curselection()
        if not sel:
            return
        i = sel[0]
        del self.app.settings["accounts"][i]
        if self.app.settings["active_account"] >= len(self.app.settings["accounts"]):
            self.app.settings["active_account"] = max(0, len(self.app.settings["accounts"]) - 1)
        self.app.settings.save()
        self._reload()


# ---------------------------------------------------------------- pages


class PlayPage(tk.Frame):
    def __init__(self, app):
        super().__init__(app.content, bg=BG)
        self.app = app

        head = tk.Frame(self, bg=BG)
        head.pack(fill="x", padx=4, pady=(4, 10))
        tk.Label(head, text="Play", bg=BG, fg=TEXT, font=mkfont(20, bold=True)).pack(anchor="w")
        tk.Label(head, text="Everything downloads automatically — just hit play.",
                 bg=BG, fg=MUTED, font=mkfont(10)).pack(anchor="w")

        # hero card
        hero = Card(self, pad=20)
        hero.pack(fill="x")
        top = tk.Frame(hero, bg=CARD)
        top.pack(fill="x")
        self.dot = Dot(top, ACCENT)
        self.dot.pack(side="left")
        self.status = tk.Label(top, text="Ready to play", bg=CARD, fg=TEXT, font=mkfont(12, bold=True))
        self.status.pack(side="left", padx=(8, 0))
        self.substatus = tk.Label(top, text="", bg=CARD, fg=MUTED, font=mkfont(9))
        self.substatus.pack(side="left", padx=(10, 0))

        ver_row = tk.Frame(hero, bg=CARD)
        ver_row.pack(fill="x", pady=(16, 4))
        tk.Label(ver_row, text="VERSION", bg=CARD, fg=MUTED, font=mkfont(8, bold=True)).pack(
            side="left", anchor="n", pady=(4, 0))
        self.version_cb = ttk.Combobox(ver_row, state="readonly", width=30,
                                       style="Dark.TCombobox", font=mkfont(10))
        self.version_cb.pack(side="left", padx=10, ipady=4)
        GhostButton(ver_row, "Manage", self.app.show_installations, width=90).pack(side="left")

        btn_row = tk.Frame(hero, bg=CARD)
        btn_row.pack(fill="x", pady=(10, 2))
        self.play_btn = RButton(btn_row, "▶   PLAY", self._play, width=230, height=52,
                                radius=14, accent=True, font=mkfont(13, bold=True))
        self.play_btn.pack(side="left")
        mid = tk.Frame(btn_row, bg=CARD)
        mid.pack(side="left", padx=12)
        GhostButton(mid, "Game Folder", self._open_folder, width=110).pack(side="left")
        GhostButton(mid, "Reinstall", self._reinstall, width=100).pack(side="left", padx=8)

        # progress card (lives in a slot so pack order stays stable)
        self.progress_slot = tk.Frame(self, bg=BG)
        self.progress_slot.pack(fill="x")
        self.progress = Card(self.progress_slot, pad=16)
        prow = tk.Frame(self.progress, bg=CARD)
        prow.pack(fill="x")
        self.pmsg = tk.Label(prow, text="Downloading...", bg=CARD, fg=TEXT, font=mkfont(10))
        self.pmsg.pack(side="left", anchor="w")
        self.pct = tk.Label(prow, text="", bg=CARD, fg=ACCENT, font=mkfont(10, bold=True))
        self.pct.pack(side="right")
        self.bar = Bar(self.progress, width=640)
        self.bar.pack(fill="x", pady=(10, 6))
        crow = tk.Frame(self.progress, bg=CARD)
        crow.pack(fill="x")
        GhostButton(crow, "Cancel", self._cancel, width=90).pack(side="right")

        # tiles
        tiles = tk.Frame(self, bg=BG)
        tiles.pack(fill="x", pady=12)
        for i in range(4):
            tiles.columnconfigure(i, weight=1, uniform="t")
        self.tile_dir = Tile(tiles, "Game Folder", "")
        self.tile_java = Tile(tiles, "Java", "auto", on_click=self.app.show_settings)
        self.tile_mem = Tile(tiles, "Memory", "4 GB", on_click=self.app.show_settings)
        self.tile_res = Tile(tiles, "Resolution", "Default", on_click=self.app.show_settings)
        for i, t in enumerate((self.tile_java, self.tile_mem, self.tile_res, self.tile_dir)):
            t.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 10, 0))

        # tips card
        tips = Card(self, pad=16)
        tips.pack(fill="x", pady=(2, 0))
        tk.Label(tips, text="OFFLINE MODE — WHAT TO KNOW", bg=CARD, fg=MUTED,
                 font=mkfont(8, bold=True)).pack(anchor="w")
        for line in ("• Singleplayer works fully — no account needed.",
                     "• Multiplayer: join servers set to offline mode / cracked (most public anarchy & PvP servers work).",
                     "• Your name is your identity on offline servers — add multiple accounts in Settings → Accounts.",
                     "• Mods & resource packs: drop them into the game folder like usual (mods/ and resourcepacks/)."):
            tk.Label(tips, text=line, bg=CARD, fg=MUTED, font=mkfont(9), anchor="w").pack(
                anchor="w", pady=(3, 0))
        self.refresh_tiles()
        self.set_state("idle")

    # ---- state
    def set_state(self, state, message=None, done=None, total=None, pid=None, version=None):
        s = self.app.settings
        acc = s.active_account() or {"name": "Player"}
        inst = self._current_install()
        if state == "idle":
            last = inst.get("last_played") if inst else 0
            lasttxt = time.strftime("%Y-%m-%d %H:%M", time.localtime(last)) if last else "never"
            self.dot.set_color(ACCENT)
            self.status.configure(text="Ready to play", fg=TEXT)
            self.substatus.configure(
                text="Hi %s — %s · last played %s" % (acc["name"],
                                                      inst["name"] if inst else "no profile", lasttxt))
            self.progress.pack_forget()
            self.play_btn.set_text("▶   PLAY")
            self.play_btn.set_enabled(True)
        elif state == "working":
            self.dot.set_color(WARN)
            self.status.configure(text="Preparing game...", fg=WARN)
            self.substatus.configure(text=message or "")
            self.progress.pack(fill="x")
            if done is not None and total:
                self.bar.set(min(1.0, done / max(1, total)))
                self.pct.configure(text="%d%%" % (done / max(1, total) * 100))
            else:
                self.bar.set(None)
                self.pct.configure(text="")
            self.pmsg.configure(text=message or "Working...")
            self.play_btn.set_enabled(False)
        elif state == "running":
            self.dot.set_color(INFO)
            self.status.configure(text="Game running", fg=INFO)
            self.substatus.configure(text="Minecraft %s · PID %s" % (version, pid))
            self.progress.pack_forget()
            self.play_btn.set_text("IN GAME")
            self.play_btn.set_enabled(False)

    def _current_install(self):
        name = self.version_cb.get()
        for inst in self.app.settings["installations"]:
            if inst["name"] == name:
                return inst
        return None

    def _play(self):
        inst = self._current_install()
        if not inst:
            self.app.toast("Create an installation first.", "warn")
            return
        if not self.app.settings["accounts"]:
            AccountsDialog(self.app)
            return
        try:
            self.app.core.launch(inst)
        except Exception as e:  # noqa: BLE001
            self.app.toast(str(e), "error")

    def _cancel(self):
        self.app.core.cancel_work()
        self.pmsg.configure(text="Cancelling...")

    def _open_folder(self):
        path = self.app.settings.game_root()
        os.makedirs(path, exist_ok=True)
        (os.startfile(path) if os.name == "nt" else subprocess.Popen(["xdg-open", path]))

    def _reinstall(self):
        inst = self._current_install()
        if not inst:
            return
        vdir = os.path.join(self.app.settings.game_root(), "versions", inst["version"])
        if os.path.isdir(vdir):
            ConfirmDialog(self.app, "Reinstall %s?" % inst["version"],
                          "This deletes the downloaded client files for this version and re-downloads them. Worlds and settings are not touched.",
                          lambda: self.app.run_install_task(inst["version"]))
        else:
            self.app.run_install_task(inst["version"])

    def refresh_tiles(self):
        s = self.app.settings
        self.tile_java.set_value("auto (Mojang)" if s["java_mode"] == "auto" else
                                 (os.path.basename(s["java_path"]) or "custom"))
        self.tile_mem.set_value("%d GB" % s["memory_gb"])
        self.tile_res.set_value("%dx%d" % (s["resolution_width"], s["resolution_height"])
                                if s["resolution_enabled"] else "Default")
        self.tile_dir.set_value(s.game_root())
        names = [i["name"] for i in s["installations"]]
        self.version_cb.configure(values=names)
        if names:
            if s["last_selected"] in names:
                self.version_cb.set(s["last_selected"])
            elif self.version_cb.get() not in names:
                self.version_cb.current(0)
            s["last_selected"] = self.version_cb.get()

    def refresh_version_list(self):
        self.refresh_tiles()


class InstallationsPage(tk.Frame):
    def __init__(self, app):
        super().__init__(app.content, bg=BG)
        self.app = app
        head = tk.Frame(self, bg=BG)
        head.pack(fill="x", padx=4, pady=(4, 10))
        tk.Label(head, text="Installations", bg=BG, fg=TEXT, font=mkfont(20, bold=True)).pack(anchor="w")
        tk.Label(head, text="Profiles for different versions.",
                 bg=BG, fg=MUTED, font=mkfont(10)).pack(anchor="w")

        bar = tk.Frame(self, bg=BG)
        bar.pack(fill="x", pady=(0, 8))
        self.search = make_entry(bar, font=mkfont(10))
        self.search.pack(side="left", fill="x", expand=True, ipady=6)
        self.search.bind("<KeyRelease>", lambda e: self.refresh())
        RButton(bar, "＋  New Installation", self._new, width=170, height=38, radius=11,
                accent=True).pack(side="left", padx=(10, 0))

        wrap = tk.Frame(self, bg=BORDER)
        wrap.pack(fill="both", expand=True)
        cols = ("name", "version", "type", "played")
        self.tree = ttk.Treeview(wrap, columns=cols, show="headings", style="Dark.Treeview")
        for cid, text, w, anchor in (("name", "Profile", 240, "w"), ("version", "Version", 140, "w"),
                                     ("type", "Type", 100, "w"), ("played", "Last Played", 170, "w")):
            self.tree.heading(cid, text=text)
            self.tree.column(cid, width=w, anchor=anchor)
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.tree.yview,
                           style="Dark.Vertical.TScrollbar")
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._sel_changed())
        self.tree.bind("<Double-Button-1>", lambda e: self._play_selected())

        actions = tk.Frame(self, bg=BG)
        actions.pack(fill="x", pady=10)
        RButton(actions, "▶  Play", self._play_selected, width=110, height=36, radius=10,
                accent=True).pack(side="left")
        GhostButton(actions, "Rename", self._rename, width=90).pack(side="left", padx=8)
        GhostButton(actions, "Delete", self._delete, width=90).pack(side="left")
        GhostButton(actions, "Show Folder", self._folder, width=110).pack(side="left", padx=8)
        self.sel_info = tk.Label(actions, text="", bg=BG, fg=MUTED, font=mkfont(9))
        self.sel_info.pack(side="right")
        self.refresh()

    def refresh(self):
        q = self.search.get().strip().lower() if hasattr(self, "search") else ""
        self.tree.delete(*self.tree.get_children())
        for i, inst in enumerate(self.app.settings["installations"]):
            if q and q not in inst["name"].lower() and q not in inst["version"].lower():
                continue
            played = time.strftime("%Y-%m-%d %H:%M", time.localtime(inst.get("last_played") or 0)) \
                if inst.get("last_played") else "never"
            self.tree.insert("", "end", iid=str(i),
                             values=(inst["name"], inst["version"], inst.get("type", "release"), played))
        self._sel_changed()

    def _selected_index(self):
        sel = self.tree.selection()
        return int(sel[0]) if sel else None

    def _sel_changed(self):
        i = self._selected_index()
        if i is None:
            self.sel_info.configure(text="")
        else:
            inst = self.app.settings["installations"][i]
            self.sel_info.configure(text="%s → %s" % (inst["name"], inst["version"]))

    def _play_selected(self):
        i = self._selected_index()
        if i is None:
            self.app.toast("Select an installation.", "warn")
            return
        self.app.show_play()
        inst = self.app.settings["installations"][i]
        self.app.play_page.version_cb.set(inst["name"])
        self.app.play_page._play()

    def _rename(self):
        i = self._selected_index()
        if i is None:
            return
        inst = self.app.settings["installations"][i]

        def apply(new_name):
            inst["name"] = new_name
            self.app.settings.save()
            self.app.play_page.refresh_tiles()
            self.refresh()
            self.app.toast("Renamed to %s" % new_name)
        PromptDialog(self.app, "Rename Installation", "New profile name:", inst["name"], apply)

    def _delete(self):
        i = self._selected_index()
        if i is None:
            return
        inst = self.app.settings["installations"][i]

        def do_delete():
            del self.app.settings["installations"][i]
            self.app.settings.save()
            self.app.play_page.refresh_tiles()
            self.refresh()
            self.app.toast("Removed %s" % inst["name"])
        ConfirmDialog(self.app, "Delete %s?" % inst["name"],
                      "Removes the profile from the list. Downloaded game files stay on disk.",
                      do_delete)

    def _folder(self):
        (os.startfile(self.app.settings.game_root()) if os.name == "nt" else subprocess.Popen(["xdg-open", self.app.settings.game_root()]))

    def _new(self):
        NewInstallDialog(self.app)


class SettingsPage(tk.Frame):
    def __init__(self, app):
        super().__init__(app.content, bg=BG)
        self.app = app
        s = app.settings

        head = tk.Frame(self, bg=BG)
        head.pack(fill="x", padx=4, pady=(4, 10))
        tk.Label(head, text="Settings", bg=BG, fg=TEXT, font=mkfont(20, bold=True)).pack(anchor="w")

        wrap = tk.Frame(self, bg=BG)
        wrap.pack(fill="both", expand=True)

        # Java card
        c1 = Card(wrap, pad=16)
        c1.pack(fill="x", pady=(0, 10))
        tk.Label(c1, text="JAVA", bg=CARD, fg=MUTED, font=mkfont(8, bold=True)).pack(anchor="w")
        self.java_mode = tk.StringVar(value=s["java_mode"])
        row = tk.Frame(c1, bg=CARD)
        row.pack(anchor="w", pady=(6, 0))
        make_radio(row, "Auto-download official Mojang runtime (recommended)", self.java_mode,
                   "auto").pack(anchor="w")
        make_radio(row, "Custom Java binary", self.java_mode, "custom").pack(anchor="w")
        jrow = tk.Frame(c1, bg=CARD)
        jrow.pack(fill="x", pady=(6, 0))
        self.java_path = make_entry(jrow)
        self.java_path.insert(0, s["java_path"])
        self.java_path.pack(side="left", fill="x", expand=True, ipady=5)
        GhostButton(jrow, "Browse", self._browse_java, width=80).pack(side="left", padx=(8, 0))
        GhostButton(jrow, "Test", self._test_java, width=70).pack(side="left", padx=(8, 0))

        # Memory card
        c2 = Card(wrap, pad=16)
        c2.pack(fill="x", pady=(0, 10))
        tk.Label(c2, text="MEMORY", bg=CARD, fg=MUTED, font=mkfont(8, bold=True)).pack(anchor="w")
        mrow = tk.Frame(c2, bg=CARD)
        mrow.pack(fill="x", pady=(6, 0))
        self.mem = tk.Scale(mrow, from_=1, to=16, orient="horizontal", resolution=1,
                            variable=tk.IntVar(value=s["memory_gb"]), bg=CARD, fg=TEXT,
                            troughcolor=BORDER, highlightthickness=0, bd=0,
                            font=mkfont(9), length=340, showvalue=True)
        self.mem.set(s["memory_gb"])
        self.mem.pack(side="left")
        tk.Label(mrow, text="GB RAM for the game", bg=CARD, fg=MUTED,
                 font=mkfont(9)).pack(side="left", padx=10)

        # Video card
        c3 = Card(wrap, pad=16)
        c3.pack(fill="x", pady=(0, 10))
        tk.Label(c3, text="VIDEO", bg=CARD, fg=MUTED, font=mkfont(8, bold=True)).pack(anchor="w")
        self.res_on = tk.BooleanVar(value=s["resolution_enabled"])
        make_check(c3, "Use custom window resolution", self.res_on).pack(anchor="w", pady=(6, 0))
        vrow = tk.Frame(c3, bg=CARD)
        vrow.pack(anchor="w", pady=(4, 0))
        tk.Label(vrow, text="Width", bg=CARD, fg=MUTED, font=mkfont(9)).pack(side="left")
        self.w_entry = make_entry(vrow, width=8)
        self.w_entry.insert(0, str(s["resolution_width"]))
        self.w_entry.pack(side="left", padx=(6, 14), ipady=4)
        tk.Label(vrow, text="Height", bg=CARD, fg=MUTED, font=mkfont(9)).pack(side="left")
        self.h_entry = make_entry(vrow, width=8)
        self.h_entry.insert(0, str(s["resolution_height"]))
        self.h_entry.pack(side="left", padx=(6, 14), ipady=4)
        self.fs = tk.BooleanVar(value=s["fullscreen"])
        make_check(vrow, "Fullscreen", self.fs).pack(side="left")

        # Directories card
        c4 = Card(wrap, pad=16)
        c4.pack(fill="x", pady=(0, 10))
        tk.Label(c4, text="GAME FOLDER", bg=CARD, fg=MUTED, font=mkfont(8, bold=True)).pack(anchor="w")
        drow = tk.Frame(c4, bg=CARD)
        drow.pack(fill="x", pady=(6, 0))
        self.gdir = make_entry(drow)
        self.gdir.insert(0, s["game_dir"])
        self.gdir.pack(side="left", fill="x", expand=True, ipady=5)
        GhostButton(drow, "Browse", self._browse_dir, width=80).pack(side="left", padx=(8, 0))
        GhostButton(drow, "Default", lambda: (self.gdir.delete(0, "end")), width=80).pack(
            side="left", padx=(8, 0))
        tk.Label(c4, text="Default: %s" % os.path.join(engine.APP_DIR, "minecraft"),
                 bg=CARD, fg=DIM, font=mkfont(8)).pack(anchor="w", pady=(4, 0))

        # Advanced card
        c5 = Card(wrap, pad=16)
        c5.pack(fill="x", pady=(0, 10))
        tk.Label(c5, text="ADVANCED", bg=CARD, fg=MUTED, font=mkfont(8, bold=True)).pack(anchor="w")
        tk.Label(c5, text="Extra JVM arguments (space separated)", bg=CARD, fg=MUTED,
                 font=mkfont(9)).pack(anchor="w", pady=(6, 0))
        self.jvm = make_entry(c5)
        self.jvm.insert(0, s["jvm_args"])
        self.jvm.pack(fill="x", ipady=5, pady=(4, 0))
        self.keep = tk.BooleanVar(value=s["keep_open"])
        make_check(c5, "Keep launcher open while the game runs", self.keep).pack(anchor="w", pady=(6, 0))

        foot = tk.Frame(self, bg=BG)
        foot.pack(fill="x", pady=(4, 6))
        RButton(foot, "Save Settings", self._save, width=150, height=40, radius=11,
                accent=True).pack(side="right")
        GhostButton(foot, "Manage Accounts", lambda: AccountsDialog(self.app), width=140).pack(
            side="left")

    def _browse_java(self):
        from tkinter import filedialog
        p = filedialog.askopenfilename(title="Select java binary")
        if p:
            self.java_path.delete(0, "end")
            self.java_path.insert(0, p)
            self.java_mode.set("custom")

    def _test_java(self):
        path = self.java_path.get().strip() or "java"
        try:
            out = subprocess.run([path, "-version"], capture_output=True, timeout=20, text=True)
            line = (out.stderr or out.stdout).splitlines()[0]
            self.app.toast(line, "info")
        except Exception as e:  # noqa: BLE001
            self.app.toast("Java test failed: %s" % e, "error")

    def _browse_dir(self):
        from tkinter import filedialog
        p = filedialog.askdirectory(title="Select game folder")
        if p:
            self.gdir.delete(0, "end")
            self.gdir.insert(0, p)

    def _save(self):
        s = self.app.settings
        s["java_mode"] = self.java_mode.get()
        s["java_path"] = self.java_path.get().strip()
        s["memory_gb"] = int(self.mem.get())
        s["resolution_enabled"] = bool(self.res_on.get())
        try:
            s["resolution_width"] = max(400, int(self.w_entry.get()))
            s["resolution_height"] = max(300, int(self.h_entry.get()))
        except ValueError:
            pass
        s["fullscreen"] = bool(self.fs.get())
        s["game_dir"] = self.gdir.get().strip()
        s["jvm_args"] = self.jvm.get().strip()
        s["keep_open"] = bool(self.keep.get())
        s.save()
        self.app.play_page.refresh_tiles()
        self.app.toast("Settings saved")


# ---------------------------------------------------------------- main app


class App(tk.Tk):
    def __init__(self, core, settings):
        super().__init__()
        self.core = core
        self.settings = settings
        self.configure(bg=BG)
        self.title(engine.APP_NAME)
        self.geometry("1080x700")
        self.minsize(940, 640)
        self._center()

        try:
            self._icon = make_block_icon(64)
            self.iconphoto(True, self._icon)
        except Exception:  # noqa: BLE001
            pass

        self._init_styles()

        container = tk.Frame(self, bg=BG)
        container.pack(fill="both", expand=True)
        self.sidebar = tk.Frame(container, bg=BG_SIDEBAR, width=216)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)
        self.content = tk.Frame(container, bg=BG)
        self.content.pack(side="left", fill="both", expand=True, padx=26, pady=18)

        self._build_sidebar()
        self.play_page = PlayPage(self)
        self.install_page = InstallationsPage(self)
        self.settings_page = SettingsPage(self)
        self.pages = {"play": self.play_page, "installations": self.install_page,
                      "settings": self.settings_page}
        self.show_play()

        self._toasts = []
        self.after(80, self._tick)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ---- styles
    def _init_styles(self):
        st = ttk.Style(self)
        try:
            st.theme_use("clam")
        except Exception:  # noqa: BLE001
            pass
        st.configure("Dark.Treeview", background=CARD, fieldbackground=CARD, foreground=TEXT,
                     rowheight=34, borderwidth=0, font=mkfont(10))
        st.map("Dark.Treeview", background=[("selected", SEL)], foreground=[("selected", ACCENT)])
        st.configure("Dark.Treeview.Heading", background=CARD2, foreground=MUTED, relief="flat",
                     font=mkfont(9, bold=True), borderwidth=0, padding=6)
        st.map("Dark.Treeview.Heading", background=[("active", CARD3)])
        st.configure("Dark.Vertical.TScrollbar", background=CARD2, troughcolor=BG,
                     borderwidth=0, arrowcolor=DIM)
        st.configure("Dark.TCombobox", fieldbackground=CARD2, background=CARD2, foreground=TEXT,
                     arrowcolor=MUTED, borderwidth=0, padding=6)
        st.map("Dark.TCombobox",
               fieldbackground=[("readonly", CARD2)],
               background=[("readonly", CARD2)],
               foreground=[("readonly", TEXT)],
               selectbackground=[("readonly", SEL)])
        self.option_add("*TCombobox*Listbox.background", CARD2)
        self.option_add("*TCombobox*Listbox.foreground", TEXT)
        self.option_add("*TCombobox*Listbox.selectBackground", SEL)
        self.option_add("*TCombobox*Listbox.selectForeground", ACCENT)
        self.option_add("*TCombobox*Listbox.font", mkfont(10))

    def _center(self):
        self.update_idletasks()
        w, h = 1080, 700
        x = (self.winfo_screenwidth() - w) // 2
        y = (self.winfo_screenheight() - h) // 3
        self.geometry("+%d+%d" % (x, y))

    # ---- sidebar
    def _build_sidebar(self):
        top = tk.Frame(self.sidebar, bg=BG_SIDEBAR)
        top.pack(fill="x", padx=20, pady=(20, 24))
        logo = tk.Canvas(top, width=40, height=40, bg=BG_SIDEBAR, highlightthickness=0)
        logo.pack(side="left")
        try:
            mini = make_block_icon(40)
            logo.create_image(0, 0, anchor="nw", image=mini)
            self._mini_icon = mini
        except Exception:  # noqa: BLE001
            draw_icon(logo, "grid", ACCENT, 20, 20, 9)
        tcol = tk.Frame(top, bg=BG_SIDEBAR)
        tcol.pack(side="left", padx=(10, 0))
        tk.Label(tcol, text="BILL", bg=BG_SIDEBAR, fg=TEXT,
                 font=mkfont(13, bold=True)).pack(anchor="w")
        tk.Label(tcol, text="MINECRAFT LAUNCHER", bg=BG_SIDEBAR, fg=DIM,
                 font=mkfont(7, bold=True)).pack(anchor="w")

        self.nav_btns = {}
        for key, label, icon in (("play", "Play", "play"),
                                 ("installations", "Installations", "grid"),
                                 ("settings", "Settings", "gear")):
            b = NavButton(self.sidebar, label, icon, lambda k=key: self.show_page(k))
            b.pack(fill="x", padx=12, pady=3)
            self.nav_btns[key] = b

        self.sidebar.rowconfigure(10, weight=1)
        spacer = tk.Frame(self.sidebar, bg=BG_SIDEBAR)
        spacer.pack(fill="both", expand=True)

        acc = tk.Frame(self.sidebar, bg=CARD, highlightthickness=1, highlightbackground=BORDER)
        acc.pack(fill="x", padx=12, pady=(0, 10))
        self.avatar_holder = tk.Frame(acc, bg=CARD)
        self.avatar_holder.pack(side="left", padx=(10, 8), pady=10)
        acol = tk.Frame(acc, bg=CARD)
        acol.pack(side="left", pady=10)
        self.acc_name = tk.Label(acol, text="", bg=CARD, fg=TEXT, font=mkfont(10, bold=True))
        self.acc_name.pack(anchor="w")
        self.acc_tag = tk.Label(acol, text="Offline account", bg=CARD, fg=MUTED, font=mkfont(8))
        self.acc_tag.pack(anchor="w")
        for w in (acc, self.avatar_holder, acol, self.acc_name, self.acc_tag):
            w.bind("<Button-1>", lambda e: AccountsDialog(self))
            w.configure(cursor="hand2")
        self.refresh_account_chip()

        GhostButton(self.sidebar, "＋  Add Account", lambda: AccountsDialog(self),
                    width=188).pack(padx=12, pady=(0, 16))

    def refresh_account_chip(self):
        acc = self.settings.active_account()
        name = acc["name"] if acc else "No account"
        self.acc_name.configure(text=name)
        for child in self.avatar_holder.winfo_children():
            child.destroy()
        if acc:
            Avatar(self.avatar_holder, acc["name"]).pack()

    # ---- navigation
    def show_page(self, key):
        for k, page in self.pages.items():
            if k == key:
                page.pack(fill="both", expand=True)
            else:
                page.pack_forget()
        for k, b in self.nav_btns.items():
            b.set_active(k == key)
        if key == "installations":
            self.install_page.refresh()

    def show_play(self):
        self.show_page("play")

    def show_installations(self):
        self.show_page("installations")

    def show_settings(self):
        self.show_page("settings")

    # ---- toasts
    def toast(self, text, kind="info"):
        colors = {"info": (CARD3, TEXT, INFO), "ok": (CARD3, TEXT, ACCENT),
                  "warn": (CARD3, TEXT, WARN), "error": (CARD3, TEXT, ERR)}
        bg, fg, edge = colors.get(kind, colors["info"])
        frame = tk.Frame(self, bg=bg, highlightthickness=1, highlightbackground=edge)
        lbl = tk.Label(frame, text=" %s " % text, bg=bg, fg=fg, font=mkfont(9), wraplength=330,
                       justify="left")
        lbl.pack(padx=12, pady=9)
        self._toasts.append(frame)
        self._place_toasts()
        self.after(3800, lambda: self._drop_toast(frame))

    def _drop_toast(self, frame):
        if frame in self._toasts:
            self._toasts.remove(frame)
            frame.destroy()
            self._place_toasts()

    def _place_toasts(self):
        y = 18
        for f in self._toasts:
            f.place(relx=1.0, y=y, x=-20, anchor="ne")
            y += f.winfo_reqheight() + 10

    # ---- tasks
    def run_install_task(self, version_id):
        core = self.core

        def fn(report, cancel):
            core.install_version(version_id, report, cancel)
            return version_id

        def done():
            self.toast("Version %s is ready to play" % version_id, "ok")
            self.play_page.refresh_tiles()

        dlg = TaskDialog(self, "Installing %s" % version_id, fn)
        self.wait_window(dlg)
        if dlg.ok:
            done()

    def create_installation(self, name, vid, vtype):
        for inst in self.settings["installations"]:
            if inst["name"] == name:
                self.toast("A profile with that name already exists.", "warn")
                return
        self.settings["installations"].append(
            {"name": name, "version": vid, "type": vtype, "created": time.time(),
             "last_played": 0})
        self.settings["last_selected"] = name
        self.settings.save()
        self.install_page.refresh()
        self.play_page.refresh_tiles()
        self.show_installations()
        self.run_install_task(vid)

    # ---- event pump
    def _tick(self):
        try:
            for ev in self.core.poll():
                kind = ev.get("kind")
                if kind == "progress":
                    self.play_page.set_state("working", message=ev.get("message"),
                                             done=ev.get("done"), total=ev.get("total"))
                elif kind == "game_started":
                    self.play_page.set_state("running", pid=ev.get("pid"), version=ev.get("version"))
                    self.toast("Minecraft %s started" % ev.get("version"), "ok")
                    if not self.settings["keep_open"]:
                        self.after(2500, self._auto_exit)
                elif kind == "game_exit":
                    code = ev.get("code", 0)
                    secs = ev.get("seconds", 0)
                    self.play_page.set_state("idle")
                    self.install_page.refresh()
                    self.play_page.refresh_tiles()
                    if code in (0, None):
                        self.toast("Game closed after %dm %ds" % (secs // 60, secs % 60), "ok")
                    else:
                        self.toast("Game exited with code %s — check Game Folder/logs" % code,
                                   "warn")
                elif kind == "error":
                    self.play_page.set_state("idle")
                    self.toast(str(ev.get("message"))[:220], "error")
                elif kind == "cancelled":
                    self.play_page.set_state("idle")
                    self.toast("Cancelled", "warn")
        finally:
            self.after(80, self._tick)

    def _auto_exit(self):
        try:
            self.destroy()
        except Exception:  # noqa: BLE001
            pass

    def _on_close(self):
        if self.core.state == "working":
            if not messagebox.askyesno(engine.APP_NAME, "A download is in progress. Quit anyway?"):
                return
            self.core.cancel_work()
        self.destroy()


def run_ui():
    settings = engine.Settings()
    engine.ensure_default_install(settings)
    if not settings["accounts"]:
        settings["accounts"] = [engine.new_account("Player")]
        settings["active_account"] = 0
        settings.save()
    core = engine.LauncherCore(settings)
    app = App(core, settings)
    app.mainloop()
    return 0
