"""Neck Lab desk helper.

Sits in the system tray on your work computer. It notices when you arrive
(first mouse or keyboard activity of the day), reminds you to take breaks and
to switch between sitting and standing, and, if you turn it on, tracks
posture with the webcam. Each reminder has Done, Snooze and Skip buttons.
The Neck Lab app reads the daily summary from http://127.0.0.1:47321.
"""
import os, sys, threading, time, webbrowser, random, subprocess, queue
import tkinter as tk
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import core
import updater

ACCENT = "#1E6A86"
# Break pop-ups rotate with the app's office mixes: a new mix each Monday,
# mix = (weeks since Monday 2026-12-14) mod 3. Walk and the band raise are in every mix.
WALK = ("Walk for 2-3 minutes", "Water, stairs or a lap of the office. Arms loose. You feel fine when you walk, so use it.")
BAND = ("Band lateral raise, 2 minutes", "Once a day: raise to shoulder height and lower slowly for 2 minutes, stopping 1-2 reps short of failure.")
BREAK_MIXES = [
    [WALK, BAND,
     ("Shrug and drop, then look far", "Shoulders up to the ears for 2 s, let them drop and breathe out. 5 times. Then look 6 m away for 20 s."),
     ("Stand up and turn", "Stand, arms crossed on the chest, turn the upper body side to side 5 times. Then walk to refill water.")],
    [WALK, BAND,
     ("Look far", "Look at something at least 6 m away for 20 s and let the shoulders drop."),
     ("Easy neck turns", "Sit tall and turn your head slowly to each side within an easy range, 5 times each way. No forcing."),
     ("Side reach and pelvic tilts", "Stand, reach one arm overhead and lean away while you breathe into the side ribs, 3 breaths each side. Then tilt the pelvis forward and back slowly 8 times.")],
    [WALK, BAND,
     ("Look far", "Look at something at least 6 m away for 20 s and let the shoulders drop."),
     ("Chin nod against a wall", "Back and head against a wall, make a small yes nod and hold 5 s, 5 times. Side neck muscles soft."),
     ("Pull-aparts and hip stretch", "Band pull-apart 15 times, shoulders down. Then a standing hip flexor stretch, tailbone tucked, 30 s each side."),
     ("Shrug and drop", "Shoulders up to the ears for 2 s, let them drop and breathe out. 5 times.")],
]


def break_ideas(today=None):
    import datetime as dt
    today = today or dt.date.today()
    weeks = (today - dt.date(2026, 12, 14)).days // 7
    return BREAK_MIXES[weeks % 3]


TEXT = {
    "arrive": ("Good morning", "Morning check-in: meditation, warm-up, sleep, phone away, distractions. It takes 30 seconds in Neck Lab.", "Open check-in", "Later"),
    "lunch": ("Welcome back from lunch", "After-lunch check-in: did you move, how's the neck, phone away again, one focus for the afternoon. 20 seconds.", "Open check-in", "Later"),
    "position": ("Time to switch", "", "Switched", "Snooze 10 min"),
    "posture": ("Shoulders creeping up", "Your shoulders have been higher than when you started this work block for a few minutes. Drop them and rest your forearms on the desk.", "OK", "Snooze 20 min"),
    "still": ("You've been very still", "About 20 minutes without moving much. No posture is wrong, staying in one is the problem. Roll the shoulders, lean back, shift your weight or stand for a minute.", "Moved", "Snooze 20 min"),
    "head_down": ("Head tipped down for a while", "If you are reading the screen, raise it so the top is near eye level, or bring the document up. If you are reading paper, that's fine; look up and far for 20 s.", "OK", "Snooze 20 min"),
}


class App:
    def __init__(self):
        self.cfg = core.load_config()
        self.tr = core.Tracker(self.cfg)
        self.root = tk.Tk()
        self.root.withdraw()
        self.popup = None
        self.popup_kind = None
        self.ui = queue.Queue()          # work for the Tk thread from other threads
        self.cam = None
        self.checking = False
        self.icon = None
        self.today_win = None
        self.push_now = threading.Event()
        self.tr.on_arrive = self.arrived
        self.tr.on_lunch = self.lunch_back
        try:
            core.serve(self.cfg, self.tr)
        except OSError as e:
            print("Local data endpoint not started:", e)
        self.tr.on_position = self.position_seen
        self.make_tray()
        if self.cfg.get("camera_enabled"):
            self.start_camera()
        if self.cfg.pop("camera_news", False):
            core.save_config(self.cfg)
            threading.Timer(8, self.notify, ["The webcam now starts by itself. It takes a short look once a minute and saves only numbers. Turn it off in the tray menu."]).start()
        threading.Thread(target=self.push_loop, daemon=True).start()
        threading.Thread(target=self.update_loop, daemon=True).start()
        self.root.after(1000, self.tick)
        self.root.after(200, self.drain)

    # ---------- main loop ----------
    def tick(self):
        try:
            r = self.tr.tick()
            if r:
                self.show(r)
        except Exception as e:
            print("tick:", e)
        self.update_tray_title()
        self.root.after(5000, self.tick)

    def drain(self):
        while not self.ui.empty():
            try:
                self.ui.get_nowait()()
            except Exception as e:
                print("ui:", e)
        self.root.after(200, self.drain)

    def push_loop(self):
        """Every 30 minutes, copy the day summaries to the GitHub data repo (if set up)."""
        while True:
            try:
                self.tr.flush()
                r = core.gh_push(self.cfg)
                if r.startswith("error"):
                    print("GitHub sync:", r)
            except Exception as e:
                print("GitHub sync:", e)
            self.push_now.wait(30 * 60)
            self.push_now.clear()

    def position_seen(self, pos):
        """The webcam saw you switch position: an open "time to switch" reminder can go."""
        self.ui.put(self.close_popup_of_position)

    def close_popup_of_position(self):
        if self.popup is not None and self.popup_kind == "position":
            self.close_popup()

    def arrived(self, ts):
        """Confirm the arrival right away and send it to the phone within a minute."""
        self.notify("Arrival registered at " + core.hhmm(ts) + ". Time for your morning check-in.")
        threading.Timer(30, self.push_now.set).start()

    def lunch_back(self, start, end):
        """After lunch: a notification plus a pop-up that opens the after-lunch check-in."""
        self.notify(f"Lunch registered {core.hhmm(start)}–{core.hhmm(end)}. Quick check-in?")
        self.ui.put(lambda: self.show({"kind": "lunch"}))
        threading.Timer(30, self.push_now.set).start()

    def open_checkin(self):
        url = (self.cfg.get("app_url") or core.DEFAULTS["app_url"]).split("#")[0]
        webbrowser.open(url + "#today")

    # ---------- updates ----------
    def update_loop(self):
        """A minute after start, then once a day: fetch a newer helper from GitHub and restart."""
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
            print("update:", e)
            return
        if not changed:
            if not quiet:
                self.notify("The desk helper is up to date.")
            return
        self.notify("Desk helper updated (%s). Restarting…" % ", ".join(changed))
        self.ui.put(self.restart)

    def restart(self):
        self.tr.flush()
        updater.restart()
        self.quit()

    # ---------- pop-ups ----------
    def show(self, r):
        kind = r["kind"]
        if kind == "break":
            title, body = random.choice(break_ideas())
            title = f"Break after {r.get('minutes', '?')} min: {title}"
            ok, later = "Done", "Snooze 10 min"
        elif kind == "position":
            to = r.get("to", "stand")
            title = "Time to stand up" if to == "stand" else "Time to sit down"
            body = "Switch position and shake out the shoulders. Moving between positions matters more than which one you're in."
            ok, later = "Switched", "Snooze 10 min"
        else:
            title, body, ok, later = TEXT[kind]
            if kind == "posture" and r.get("side") in ("right", "left"):
                title = f"Your {r['side']} shoulder is creeping up"
                body = f"It has been higher than when you started this work block for a few minutes. Let it drop and rest the {r['side']} forearm on the desk."
        self.close_popup()
        w = tk.Toplevel(self.root)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.configure(bg="white", highlightbackground=ACCENT, highlightthickness=2)
        tk.Label(w, text=title, bg="white", fg="#13212A", font=("Segoe UI", 12, "bold"), wraplength=330, justify="left").pack(anchor="w", padx=14, pady=(12, 4))
        if body:
            tk.Label(w, text=body, bg="white", fg="#566872", font=("Segoe UI", 10), wraplength=330, justify="left").pack(anchor="w", padx=14)
        row = tk.Frame(w, bg="white")
        row.pack(fill="x", padx=14, pady=12)
        def press(ans):
            self.tr.answer(kind, ans)
            self.close_popup()
            if kind in ("arrive", "lunch") and ans == "done":
                self.open_checkin()
        tk.Button(row, text=ok, command=lambda: press("done"), bg=ACCENT, fg="white", relief="flat", padx=12, pady=4).pack(side="left")
        tk.Button(row, text=later, command=lambda: press("snoozed"), relief="flat", padx=10, pady=4).pack(side="left", padx=6)
        if kind in ("break", "position"):
            tk.Button(row, text="Skip", command=lambda: press("skipped"), relief="flat", padx=10, pady=4).pack(side="left")
        w.update_idletasks()
        sw, sh = w.winfo_screenwidth(), w.winfo_screenheight()
        w.geometry(f"+{sw - w.winfo_reqwidth() - 24}+{sh - w.winfo_reqheight() - 72}")
        self.popup, self.popup_kind = w, kind
        self.bell()
        # Unanswered after 10 minutes counts as ignored.
        w.after(10 * 60 * 1000, lambda: (self.popup is w) and press("ignored"))

    def close_popup(self):
        if self.popup is not None:
            try:
                self.popup.destroy()
            except tk.TclError:
                pass
            self.popup = None

    def bell(self):
        try:
            self.root.bell()
        except tk.TclError:
            pass

    # ---------- camera ----------
    def start_camera(self):
        import posture
        if self.cam is None:
            self.cam = posture.Camera(self.cfg, core.HOME)
            self.cam_lock = threading.Lock()
            threading.Thread(target=self.cam.loop, args=(self.tr, self.camera_wanted), daemon=True).start()

    def camera_wanted(self):
        """While you use the computer, and as long as the webcam keeps seeing you after that."""
        idle = self.tr.idle()
        return idle is not None and (idle < 120 or (idle < 30 * 60 and time.time() - self.tr.seen_at < 150))

    def toggle_camera(self, *_):
        self.cfg["camera_enabled"] = not self.cfg["camera_enabled"]
        core.save_config(self.cfg)
        if self.cfg["camera_enabled"]:
            self.check_camera()            # shows the view for 20 s, then tracking starts by itself

    def check_camera(self, *_):
        """Show the webcam view with live numbers for 20 seconds, so you can aim the camera."""
        import posture
        if self.checking:
            return
        self.checking = True
        def run():
            was = self.cfg["camera_enabled"]
            self.cfg["camera_enabled"] = False       # pause the sampling loop: only one user of the camera at a time
            try:
                if self.cam:
                    time.sleep(8)         # a look in progress takes a few seconds
                cam = posture.Camera(self.cfg, core.HOME)
                try:
                    seen = cam.preview()
                finally:
                    cam.release()
                if seen is None:
                    msg = "The webcam gave no picture. Is another program using it?"
                elif seen < 0.7:
                    msg = "Your face and both shoulders weren't visible most of the time. Tilt the camera down a little or add light, then try Check webcam view again."
                else:
                    msg = "The webcam sees you well. There is nothing to calibrate: it compares you with the start of each work block."
            except Exception as e:
                msg = "Webcam check failed: %s" % e
            finally:
                self.cfg["camera_enabled"] = was
                self.checking = False
            if was:
                self.ui.put(self.start_camera)
            self.notify(msg)
        threading.Thread(target=run, daemon=True).start()

    # ---------- tray ----------
    def notify(self, msg):
        if self.icon is not None and getattr(self.icon, "HAS_NOTIFICATION", False):
            try:
                self.icon.notify(msg, "Neck Lab")
                return
            except Exception:
                pass
        print(msg)

    def make_tray(self):
        try:
            import pystray
            from PIL import Image, ImageDraw
        except ImportError:
            print("pystray not installed: running without a tray icon")
            return
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([2, 2, 62, 62], 12, fill=ACCENT)
        d.ellipse([30, 8, 46, 24], outline="white", width=4)
        d.line([34, 28, 26, 56], fill="white", width=5)
        M, I = pystray.Menu, pystray.MenuItem
        q = lambda f: (lambda *_: self.ui.put(f))
        menu = M(
            I(lambda _: self.status_text(), None, enabled=False),
            I("Today", M(lambda: [I(t, None, enabled=False) for t in self.today_lines()] + [M.SEPARATOR, I("Open Today window", q(self.show_today))])),
            M.SEPARATOR,
            I("Sitting", q(lambda: self.tr.set_position("sit")), checked=lambda _: self.tr.position == "sit", radio=True),
            I("Standing", q(lambda: self.tr.set_position("stand")), checked=lambda _: self.tr.position == "stand", radio=True),
            M.SEPARATOR,
            I("Warm-up done", q(lambda: self.tr.event("warmup"))),
            I("Take a break now", q(lambda: self.show({"kind": "break", "minutes": round((time.time() - (self.tr.work_since or time.time())) / 60)}))),
            I("Pause reminders for 1 hour", q(lambda: setattr(self.tr, "paused_until", time.time() + 3600))),
            M.SEPARATOR,
            I("Webcam posture tracking", q(self.toggle_camera), checked=lambda _: self.cfg["camera_enabled"]),
            I("Check webcam view", q(self.check_camera)),
            M.SEPARATOR,
            I("Open Neck Lab", lambda *_: webbrowser.open(self.cfg.get("app_url") or core.DEFAULTS["app_url"])),
            I("Open settings file", lambda *_: open_path(core.CONFIG_PATH)),
            I("Check for updates", lambda *_: threading.Thread(target=self.run_update, daemon=True).start()),
            I("Quit", q(self.quit)),
        )
        self.icon = pystray.Icon("neck-lab", img, "Neck Lab", menu)
        if sys.platform == "darwin":
            print("On a Mac the tray icon isn't available in this build; reminders still work.")
            self.icon = None
            return
        self.icon.run_detached()

    def today_lines(self):
        try:
            return core.today_lines(self.tr)
        except Exception as e:
            return ["Couldn't read today: %s" % e]

    def show_today(self):
        """A small window with today's details. It refreshes every 30 s."""
        if self.today_win is not None and self.today_win.winfo_exists():
            self.today_win.deiconify()
            self.today_win.lift()
            return
        w = tk.Toplevel(self.root)
        w.title("Neck Lab · Today")
        w.attributes("-topmost", True)
        w.configure(bg="white", padx=18, pady=14)
        w.resizable(False, False)
        tk.Label(w, text="Today at the desk", font=("Segoe UI", 13, "bold"), fg=ACCENT, bg="white").pack(anchor="w")
        body = tk.Label(w, justify="left", font=("Segoe UI", 10), bg="white")
        body.pack(anchor="w", pady=(6, 10))
        foot = tk.Frame(w, bg="white")
        foot.pack(fill="x")
        tk.Button(foot, text="Open Neck Lab", command=lambda: webbrowser.open(self.cfg.get("app_url") or core.DEFAULTS["app_url"])).pack(side="left")
        tk.Button(foot, text="Close", command=w.destroy).pack(side="right")

        def refresh():
            if not w.winfo_exists():
                return
            body.configure(text="\n".join(self.today_lines()))
            w.after(30000, refresh)
        refresh()
        w.update_idletasks()
        x = w.winfo_screenwidth() - w.winfo_width() - 40
        y = w.winfo_screenheight() - w.winfo_height() - 260   # above the reminder pop-ups
        w.geometry(f"+{x}+{y}")
        self.today_win = w

    def status_text(self):
        t = self.tr
        if not t.at_desk:
            return "Away"
        if t.away_since:
            return "Away since " + core.hhmm(t.away_since)
        mins = round((time.time() - (t.work_since or time.time())) / 60)
        return f"{'Standing' if t.position == 'stand' else 'Sitting'} · {mins} min since break"

    def update_tray_title(self):
        if self.icon is not None:
            try:
                self.icon.title = "Neck Lab · " + self.status_text()
                self.icon.update_menu()
            except Exception:
                pass

    def quit(self):
        self.tr.flush()
        if self.cam:
            self.cam.stop.set()
        if self.icon is not None:
            self.icon.stop()
        self.root.destroy()


def open_path(p):
    if sys.platform == "win32":
        os.startfile(p)
    elif sys.platform == "darwin":
        subprocess.run(["open", p])
    else:
        subprocess.run(["xdg-open", p])


if __name__ == "__main__":
    time.sleep(float(os.environ.pop("NECKLAB_RESTART_WAIT", "0") or 0))   # after an update, let the old copy exit
    app = App()
    try:
        app.root.mainloop()
    finally:
        app.tr.flush()
        os._exit(0)   # don't wait for the tray thread
