"""Morning Check-in helper.

A small tray app for the work computer. When you sit down in the morning it
pops up a reminder to do your check-in, and at the end of the day one for the
check-out. Each reminder opens the app or lets you postpone it. If you move
the check-in to later inside the app, the helper reminds you at that time.
The app tells the helper what's done through http://127.0.0.1:47322, which
only this computer can reach.
"""
import ctypes, datetime as dt, json, os, queue, subprocess, sys, threading, time, webbrowser
import tkinter as tk
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import reminders as R
import updater

HOME = os.path.join(os.path.expanduser("~"), ".morning-checkin")
CONFIG = os.path.join(HOME, "config.json")
STATE = os.path.join(HOME, "state.json")
GREEN = "#2F6B5A"
VERSION = 1


def load_json(p, default):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(p, data):
    os.makedirs(HOME, exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, p)


def idle_seconds():
    """Seconds since the last keyboard or mouse input (None if unknown)."""
    try:
        if sys.platform == "win32":
            class LII(ctypes.Structure):
                _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
            li = LII(); li.cbSize = ctypes.sizeof(li)
            k32 = ctypes.windll.kernel32
            k32.GetTickCount.restype = ctypes.c_uint32
            if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(li)):
                return ((k32.GetTickCount() - li.dwTime) & 0xFFFFFFFF) / 1000.0
            return None
        if sys.platform == "darwin":
            out = subprocess.run(["ioreg", "-c", "IOHIDSystem"], capture_output=True, text=True).stdout
            for line in out.splitlines():
                if "HIDIdleTime" in line:
                    return int(line.split("=")[-1].strip()) / 1e9
    except Exception:
        pass
    return None


TEXT = {
    "morning": ("Morning check-in", "Meditation, warm-up, sleep, phone away, distractions. Two minutes before you start.",
                "Open check-in", [("In 1 h", 60), ("In 2 h", 120), ("Not today", None)]),
    "evening": ("Time to check out", "How did today go? Rate your performance and focus, and log the hours you played.",
                "Open check-out", [("In 30 min", 30), ("In 1 h", 60), ("Not today", None)]),
}


class App:
    def __init__(self):
        self.cfg = dict(R.DEFAULTS)
        self.cfg.update(load_json(CONFIG, {}))
        if not os.path.exists(CONFIG):
            save_json(CONFIG, self.cfg)
        self.lock = threading.Lock()
        self.state = load_json(STATE, None) or R.fresh(dt.date.today())
        self.roll_day()
        self.root = tk.Tk()
        self.root.withdraw()
        self.popup = None
        self.ui = queue.Queue()
        self.icon = None
        self.serve()
        self.make_tray()
        threading.Thread(target=self.update_loop, daemon=True).start()
        self.root.after(2000, self.tick)
        self.root.after(200, self.drain)

    # ---------- state ----------
    def roll_day(self):
        today = dt.date.today().isoformat()
        if self.state.get("day") != today:
            self.state = R.fresh(dt.date.today())
            self.save()

    def save(self):
        save_json(STATE, self.state)

    def url(self, view=""):
        base = (self.cfg.get("app_url") or R.DEFAULTS["app_url"]).split("#")[0].split("?")[0]
        return base + "?helper=1" + ("#" + view if view else "")

    # ---------- main loop ----------
    def tick(self):
        try:
            with self.lock:
                self.roll_day()
                idle = idle_seconds()
                active = idle is None or idle < 60
                now = dt.datetime.now()
                if active and not self.state["arrived"] and now.timestamp() >= R.at(now.date(), self.cfg["morning_from"]):
                    self.state["arrived"] = now.timestamp(); self.save()
                kind = None if self.popup is not None else R.due(self.state, self.cfg, now, active)
            if kind:
                self.show(kind)
            self.update_tray()
        except Exception as e:
            print("tick:", e)
        self.root.after(20000, self.tick)

    def drain(self):
        while not self.ui.empty():
            try:
                self.ui.get_nowait()()
            except Exception as e:
                print("ui:", e)
        self.root.after(200, self.drain)

    # ---------- pop-up ----------
    def show(self, kind):
        title, body, ok, laters = TEXT[kind]
        key = "morning_until" if kind == "morning" else "evening_until"
        self.close_popup()
        w = tk.Toplevel(self.root)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.configure(bg="white", highlightbackground=GREEN, highlightthickness=2)
        tk.Label(w, text=title, bg="white", fg="#1D2522", font=("Segoe UI", 12, "bold")).pack(anchor="w", padx=14, pady=(12, 4))
        tk.Label(w, text=body, bg="white", fg="#5F6B66", font=("Segoe UI", 10), wraplength=340, justify="left").pack(anchor="w", padx=14)
        row = tk.Frame(w, bg="white")
        row.pack(fill="x", padx=14, pady=12)

        def snooze(mins):
            with self.lock:
                self.state[key] = "skip" if mins is None else time.time() + mins * 60
                self.save()
            self.close_popup()

        def open_app():
            # Opening counts as handled. If he then moves the check-in in the app, the app tells us the new time.
            snooze(None)
            webbrowser.open(self.url("today" if kind == "morning" else "out"))

        tk.Button(row, text=ok, command=open_app, bg=GREEN, fg="white", activebackground=GREEN, activeforeground="white",
                  relief="flat", padx=12, pady=4).pack(side="left")
        for label, mins in laters:
            tk.Button(row, text=label, command=lambda m=mins: snooze(m), relief="flat", padx=8, pady=4).pack(side="left", padx=(6, 0))
        w.update_idletasks()
        sw, sh = w.winfo_screenwidth(), w.winfo_screenheight()
        w.geometry(f"+{sw - w.winfo_reqwidth() - 24}+{sh - w.winfo_reqheight() - 72}")
        self.popup = w
        try:
            self.root.bell()
        except tk.TclError:
            pass
        # Not answered in 15 minutes: close it and ask again in 30.
        w.after(15 * 60 * 1000, lambda: (self.popup is w) and snooze(30))

    def close_popup(self):
        if self.popup is not None:
            try:
                self.popup.destroy()
            except tk.TclError:
                pass
            self.popup = None

    # ---------- local endpoint for the app ----------
    def serve(self):
        app = self

        class H(BaseHTTPRequestHandler):
            def _send(self, code, body=None):
                data = json.dumps(body or {}).encode()
                self.send_response(code)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Private-Network", "true")
                self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_OPTIONS(self):
                self._send(204)

            def do_GET(self):
                u = urlparse(self.path)
                if u.path == "/report":
                    q = {k: v[0] for k, v in parse_qs(u.query).items()}
                    with app.lock:
                        app.roll_day()
                        R.apply_report(app.state, q, dt.datetime.now())
                        app.save()
                    app.ui.put(app.close_if_done)
                    self._send(200, {"ok": True})
                elif u.path == "/status":
                    self._send(200, {"ok": True, "app": "morning-checkin-helper", "version": VERSION})
                else:
                    self._send(404)

            def log_message(self, *a):
                pass

        try:
            srv = ThreadingHTTPServer(("127.0.0.1", int(self.cfg.get("port", 47322))), H)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
        except OSError as e:
            print("Local endpoint not started:", e)

    def close_if_done(self):
        if self.popup is not None and self.state["checked_in"]:
            self.close_popup()

    # ---------- tray ----------
    def status_text(self):
        s = self.state
        a = "Checked in" if s["checked_in"] else "Not checked in"
        b = "checked out" if s["checked_out"] else "not checked out"
        mu = s["morning_until"]
        if not s["checked_in"] and isinstance(mu, (int, float)) and mu > time.time():
            a += " (reminder " + dt.datetime.fromtimestamp(mu).strftime("%H:%M") + ")"
        return f"Today: {a}, {b}"

    def remind_in(self, mins):
        with self.lock:
            k = "evening_until" if self.state["checked_in"] else "morning_until"
            self.state[k] = time.time() + mins * 60
            self.save()

    def mark(self, key):
        with self.lock:
            self.state[key] = True
            self.save()
        self.close_popup()

    def make_tray(self):
        if sys.platform == "darwin":
            print("No tray icon on a Mac in this build; reminders still pop up.")
            return
        try:
            import pystray
            from PIL import Image, ImageDraw
        except ImportError:
            print("pystray not installed: running without a tray icon")
            return
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([2, 2, 62, 62], 14, fill=GREEN)
        d.ellipse([20, 26, 44, 50], fill="#F4C25B")
        d.rectangle([4, 38, 60, 60], fill=GREEN)
        d.line([10, 38, 54, 38], fill="white", width=3)
        d.line([22, 48, 28, 54, 40, 42], fill="white", width=4)
        M, I = pystray.Menu, pystray.MenuItem
        q = lambda f: (lambda *_: self.ui.put(f))
        menu = M(
            I(lambda _: self.status_text(), None, enabled=False),
            M.SEPARATOR,
            I("Open check-in", lambda *_: webbrowser.open(self.url("today")), default=True),
            I("Open check-out", lambda *_: webbrowser.open(self.url("out"))),
            I("Open graphs", lambda *_: webbrowser.open(self.url("hist"))),
            M.SEPARATOR,
            I("Remind me in 1 hour", q(lambda: self.remind_in(60))),
            I("Remind me in 2 hours", q(lambda: self.remind_in(120))),
            I("Mark check-in done", q(lambda: self.mark("checked_in"))),
            I("Mark check-out done", q(lambda: self.mark("checked_out"))),
            M.SEPARATOR,
            I("Settings (reminder times)", lambda *_: open_path(CONFIG)),
            I("Check for updates", lambda *_: threading.Thread(target=self.run_update, daemon=True).start()),
            I("Quit", q(self.quit)),
        )
        self.icon = pystray.Icon("morning-checkin", img, "Morning Check-in", menu)
        self.icon.run_detached()

    def update_tray(self):
        if self.icon is not None:
            try:
                self.icon.title = "Morning Check-in · " + self.status_text()
                self.icon.update_menu()
            except Exception:
                pass

    def notify(self, msg):
        if self.icon is not None and getattr(self.icon, "HAS_NOTIFICATION", False):
            try:
                self.icon.notify(msg, "Morning Check-in")
                return
            except Exception:
                pass
        print(msg)

    # ---------- updates ----------
    def update_loop(self):
        time.sleep(60)
        while True:
            if self.cfg.get("auto_update", True):
                self.run_update(quiet=True)
            time.sleep(24 * 3600)

    def run_update(self, quiet=False):
        try:
            changed = updater.update()
        except Exception as e:
            if not quiet:
                self.notify("Couldn't check for updates: %s" % e)
            return
        if not changed:
            if not quiet:
                self.notify("The helper is up to date.")
            return
        self.notify("Helper updated. Restarting…")
        self.ui.put(self.restart)

    def restart(self):
        updater.restart()
        self.quit()

    def quit(self):
        if self.icon is not None:
            self.icon.stop()
        self.root.destroy()


def open_path(p):
    if sys.platform == "win32":
        os.startfile(p)
    elif sys.platform == "darwin":
        subprocess.run(["open", "-t", p])
    else:
        subprocess.run(["xdg-open", p])


if __name__ == "__main__":
    time.sleep(float(os.environ.pop("CHECKIN_RESTART_WAIT", "0") or 0))
    app = App()
    try:
        app.root.mainloop()
    finally:
        os._exit(0)
