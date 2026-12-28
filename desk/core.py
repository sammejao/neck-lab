"""Neck Lab desk helper: activity tracking, reminders and the daily summary.

Everything here is plain Python with no UI, so it can be tested on its own.
The UI (tray icon and pop-ups) lives in neck_lab_desk.py.
"""
import json, os, sys, time, threading, datetime as dt, ctypes, subprocess, statistics
from posture import KEYS as TRACK_KEYS, medians
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOME = os.path.join(os.path.expanduser("~"), ".neck-lab")
DAYS = os.path.join(HOME, "days")
CONFIG_PATH = os.path.join(HOME, "config.json")

DEFAULTS = {
    "break_every_min": 40,        # remind to take a break after this much unbroken work
    "position_every_min": 30,     # remind to switch sit/stand this often (0 = off)
    "snooze_min": 10,
    "natural_break_min": 2,       # no mouse/keyboard for this long counts as a break
    "arrival_gap_hours": 3,
    "lunch_window": [10.5, 14.5],   # a long break that starts between these hours is lunch
    "lunch_min": 30,              # minutes away that count as lunch rather than a short break
    "auto_update": True,          # fetch a newer helper from GitHub once a day and restart
    "day_start_hour": 4,          # activity before this hour belongs to the night before, not your arrival       # activity after this long away counts as arriving
    "workday": [6, 20],           # only remind between these hours
    "camera_enabled": True,       # starts by itself when you're at the computer
    "camera_auto_set": True,      # internal: settings files without this are switched to automatic once
    "camera_index": 0,
    "camera_every_s": 60,         # a 3-second look this often; the camera is free in between
    "camera_vfov": 43,            # webcam's vertical field of view in degrees; only scales the distance in cm
    "posture_nudges": True,       # pop-up when shoulders stay raised for a while
    "still_nudge_min": 20,        # webcam: pop-up after this long without moving head or body
    "down_nudge_min": 15,         # webcam: pop-up when the head stays tipped down this long
    "port": 47321,
    "allowed_origins": ["*"],     # set to your app's address, e.g. https://you.github.io
    "app_url": "https://sammejao.github.io/neck-lab/",  # your Neck Lab address, opened from the tray menu
    "github_repo": "",            # owner/name of your private data repo (same as in the app)
    "github_token": "",           # the same access token you pasted in the app
}


def load_config():
    os.makedirs(DAYS, exist_ok=True)
    cfg = dict(DEFAULTS)
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            saved = json.load(f)
        if "camera_auto_set" not in saved:           # Samuel asked for the webcam to start by itself (2026-12-28)
            saved.update(camera_enabled=True, camera_auto_set=True, camera_news=True)
        cfg.update(saved)
    except FileNotFoundError:
        save_config(cfg)
    except Exception as e:
        print("config unreadable, using defaults:", e)
    return cfg


def save_config(cfg):
    os.makedirs(HOME, exist_ok=True)
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
    os.replace(tmp, CONFIG_PATH)


# ---------- idle time from the operating system (no keyboard or mouse hooks) ----------
def idle_seconds():
    if sys.platform == "win32":
        class LASTINPUTINFO(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
        li = LASTINPUTINFO()
        li.cbSize = ctypes.sizeof(li)
        k32 = ctypes.windll.kernel32
        k32.GetTickCount.restype = ctypes.c_uint32   # default is a signed int: after ~25 days uptime it went negative
        if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(li)):
            return ((k32.GetTickCount() - li.dwTime) & 0xFFFFFFFF) / 1000.0
        return None
    if sys.platform == "darwin":
        out = subprocess.run(["ioreg", "-c", "IOHIDSystem"], capture_output=True, text=True).stdout
        for line in out.splitlines():
            if "HIDIdleTime" in line:
                return int(line.split("=")[-1].strip()) / 1e9
        return None
    try:  # Linux with X11
        out = subprocess.run(["xprintidle"], capture_output=True, text=True).stdout.strip()
        return int(out) / 1000.0
    except Exception:
        return None


# ---------- the day log ----------
def day_path(day):
    return os.path.join(DAYS, f"{day}.json")


def load_day(day):
    try:
        with open(day_path(day), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {"date": day, "events": [], "minutes": {}, "posture": []}


def save_day(d):
    tmp = day_path(d["date"]) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f)
    os.replace(tmp, day_path(d["date"]))


def hhmm(ts):
    return dt.datetime.fromtimestamp(ts).strftime("%H:%M")


def is_lunch(e, cfg=None):
    """A break of lunch_min or more that started inside the lunch window."""
    if "lunch" in e:
        return bool(e["lunch"])
    cfg = cfg or DEFAULTS
    start = dt.datetime.fromtimestamp(e["ts"] - e.get("dur", 0))
    h = start.hour + start.minute / 60
    return e.get("dur", 0) >= cfg["lunch_min"] * 60 and cfg["lunch_window"][0] <= h < cfg["lunch_window"][1]


def summarize(d):
    """Turn one day's raw log into the summary the app shows and Claude reads."""
    ev = d.get("events", [])
    mins = d.get("minutes", {})
    active = [m for m, v in mins.items() if v.get("a")]
    s = {"date": d["date"], "source": "desk-helper"}
    start = "%02d:00" % d.get("day_start_hour", 4)
    arr = next((e for e in ev if e["t"] == "arrive" and hhmm(e["ts"]) >= start), None)
    day_active = sorted(m for m in active if m >= start)
    s["arrival"] = hhmm(arr["ts"]) if arr else (day_active[0] if day_active else None)
    s["last_activity"] = max(active) if active else None
    s["active_min"] = len(active)
    s["sit_min"] = sum(1 for m in active if mins[m].get("p") == "sit")
    s["stand_min"] = sum(1 for m in active if mins[m].get("p") == "stand")
    breaks = [e for e in ev if e["t"] == "break_end"]
    lunch = next((e for e in breaks if is_lunch(e)), None)
    short = [e for e in breaks if e is not lunch]
    s["breaks"] = len(short)
    s["break_min"] = round(sum(e.get("dur", 0) for e in short) / 60, 1)
    s["lunch"] = {"start": hhmm(lunch["ts"] - lunch.get("dur", 0)), "end": hhmm(lunch["ts"]),
                  "min": round(lunch.get("dur", 0) / 60)} if lunch else None
    # longest stretch of active minutes without a break
    # A gap of 2+ minutes in activity, or a logged break, ends a stretch.
    break_mins = {hhmm(e["ts"]) for e in breaks}
    longest = cur = 0
    prev = None
    for m in sorted(active):
        t = dt.datetime.strptime(m, "%H:%M")
        cur = cur + 1 if prev and (t - prev).seconds <= 60 * 2 and m not in break_mins else 1
        longest = max(longest, cur)
        prev = t
    s["longest_stretch_min"] = longest
    rem = {}
    for e in ev:
        if e["t"] == "reminder":
            k = e.get("kind", "?")
            r = rem.setdefault(k, {"shown": 0, "done": 0, "snoozed": 0, "skipped": 0, "ignored": 0})
            r["shown"] += 1
            r[e.get("answer", "ignored")] = r.get(e.get("answer", "ignored"), 0) + 1
    s["reminders"] = rem
    s["warmup_done"] = any(e["t"] == "warmup" for e in ev)
    s["posture"] = posture_summary(d.get("posture", []))
    if s["posture"]:
        s["posture"]["change"] = posture_change(d.get("track", {}))
        s["posture"]["typical"] = posture_typical(d.get("track", {}))
        s["track"] = track_rows(d.get("track", {}))
    # 30-minute timeline for charts
    tl = {}
    for m in active:
        h, mi = m.split(":")
        key = f"{h}:{'00' if int(mi) < 30 else '30'}"
        b = tl.setdefault(key, {"active": 0, "stand": 0})
        b["active"] += 1
        b["stand"] += mins[m].get("p") == "stand"
    for p in d.get("posture", []):
        h, mi = hhmm(p["ts"]).split(":")
        key = f"{h}:{'00' if int(mi) < 30 else '30'}"
        b = tl.setdefault(key, {"active": 0, "stand": 0})
        b.setdefault("_n", 0)
        b["_n"] += 1
        b.setdefault("_raised", 0)
        b["_raised"] += bool(p.get("raised"))
        b.setdefault("_fwd", 0)
        b["_fwd"] += bool(p.get("forward"))
    for b in tl.values():
        n = b.pop("_n", 0)
        r = b.pop("_raised", 0)
        f = b.pop("_fwd", 0)
        if n:
            b["raised_pct"] = round(100 * r / n)
            b["forward_pct"] = round(100 * f / n)
    s["timeline"] = dict(sorted(tl.items()))
    return s


def posture_summary(samples):
    ok = [p for p in samples if p.get("ok")]
    if not ok:
        return None
    share = lambda test, base: round(100 * sum(1 for p in base if test(p)) / len(base)) if base else None
    cmp_ = [p for p in ok if "raised" in p]        # frames that could be compared with the start of their work block
    pct = lambda k: share(lambda p: p.get(k), cmp_)
    tilts = [p["tilt"] for p in ok if p.get("tilt") is not None]
    return {
        "samples": len(ok),
        "shoulders_raised_pct": pct("raised"),
        "right_raised_pct": share(lambda p: p.get("raised") in ("right", "both"), cmp_),
        "left_raised_pct": share(lambda p: p.get("raised") in ("left", "both"), cmp_),
        "right_shoulder_high_pct": pct("right_high"),
        "left_shoulder_high_pct": pct("left_high"),
        "right_above_left_pct": share(lambda p: p.get("lvl") == "right", ok),
        "left_above_right_pct": share(lambda p: p.get("lvl") == "left", ok),
        "head_forward_pct": pct("forward"),
        "head_down_pct": pct("down"),
        "head_tilted_pct": pct("tilted"),
        "head_tilt_deg_median": round(statistics.median(tilts), 1) if tilts else None,
        "turned_right_pct": share(lambda p: p.get("turned") == "right", ok),
        "turned_left_pct": share(lambda p: p.get("turned") == "left", ok),
        "still_pct": share(lambda p: p.get("moved") is False, ok),
        "note": "Webcam, front view. Percentages are the share of time that differed from the start of the same work block (minutes 1-6), not from a recorded reference. right_above_left_pct is plain alignment (3 degrees or more off level). Days before 2026-12-28 used a recorded reference and are not comparable.",
    }


# ---------- posture change within work blocks ----------
BLOCK_GAP_MIN = 3               # this many minutes without webcam data starts a new block
BLOCK_START = (1, 6)            # minutes that define a block's start; the first minute is settling in
BLOCK_BINS = ((6, 15), (15, 30), (30, 45), (45, None))


def _mins(hm):
    return int(hm[:2]) * 60 + int(hm[3:5])


def posture_blocks(track):
    """Split the per-minute values into work blocks: [[(minutes since block start, row), ...], ...]."""
    out, prev = [], None
    for hm in sorted(track):
        t, row = _mins(hm), track[hm]
        if prev is None or t - prev[0] > BLOCK_GAP_MIN or row.get("p") != prev[1]:
            out.append([])
            t0 = t
        out[-1].append((t - t0, row))
        prev = (t, row.get("p"))
    return out


def posture_change(track):
    """How posture differs from the start of each work block, by minutes worked. None without a long enough block."""
    starts, bins = [], [[] for _ in BLOCK_BINS]
    for block in posture_blocks(track):
        first = [r for m, r in block if BLOCK_START[0] <= m < BLOCK_START[1]]
        if len(first) < 2 or not any(m >= BLOCK_START[1] for m, _ in block):
            continue
        start = medians(first)
        starts.append(start)
        for m, r in block:
            for i, (a, b) in enumerate(BLOCK_BINS):
                if m >= a and (b is None or m < b):
                    d = {k: None if r.get(k) is None or start[k] is None else r[k] - start[k] for k in TRACK_KEYS}
                    d["dist_pct"] = 100 * (r["dist"] / start["dist"] - 1)
                    bins[i].append(d)
    if not starts:
        return None
    keys = TRACK_KEYS + ("dist_pct",)
    return {"blocks": len(starts), "start": medians(starts, nd=1),
            "bins": [{"from": a, "to": b, "n": len(rows), "d": medians(rows, keys, 1)}
                     for (a, b), rows in zip(BLOCK_BINS, bins) if len(rows) >= 3]}


def posture_typical(track):
    """The day's middle values, for comparing with general desk guidance."""
    rows = list(track.values())
    return medians(rows, nd=1) if len(rows) >= 10 else None


def track_rows(track, step=15):
    """Medians per 15 minutes for the app's charts: [["09:15", *TRACK_KEYS values], ...]."""
    groups = {}
    for hm, r in track.items():
        t = _mins(hm) // step * step
        groups.setdefault(f"{t // 60:02d}:{t % 60:02d}", []).append(r)
    return [[k] + list(medians(v, nd=1).values()) for k, v in sorted(groups.items()) if len(v) >= 2]


def change_line(change):
    """One line for the tray: what differs late in a work block."""
    if not change or not change["bins"]:
        return None
    b = change["bins"][-1]
    d = b["d"]
    return (f"After {b['from']}+ min: ear-to-shoulder right {d['gr']:+.1f} cm, left {d['gl']:+.1f} cm"
            f" · distance {d['dist_pct']:+.0f}% · head tilt {d['roll']:+.0f}°")


def today_lines(tracker, now=None):
    """Live details of today for the tray menu and the Today window."""
    now = now or tracker.now()
    with tracker.lock:
        log = tracker._ensure_day(now)
        d = json.loads(json.dumps(log))
    s = summarize(d)
    if not s["active_min"]:
        return ["Not at the desk yet today"]
    h, m = divmod(s["active_min"], 60)
    lines = ["Arrived " + (s["arrival"] or "–") + (" · warm-up done" if s["warmup_done"] else "")]
    lines.append(f"At the desk {h} h {m:02d} min" + (f" · standing {s['stand_min']} min" if s["stand_min"] else ""))
    if tracker.at_desk and tracker.work_since:
        lines.append(f"Since last break: {round((now - tracker.work_since) / 60)} min")
    if s.get("lunch"):
        L = s["lunch"]
        lines.append(f"Lunch {L['start']}–{L['end']} ({L['min']} min)")
    lines.append(f"Breaks: {s['breaks']}" + (f" ({s['break_min']:g} min)" if s["breaks"] else "") + f" · longest stretch {s['longest_stretch_min']} min")
    r = s["reminders"]
    shown = sum(v["shown"] for v in r.values())
    if shown:
        lines.append(f"Reminders: {shown} shown, {sum(v.get('done', 0) for v in r.values())} done")
    p = s.get("posture")
    if p:
        if p["shoulders_raised_pct"] is not None:
            lines.append(f"Vs start of each work block: shoulders up {p['shoulders_raised_pct']}% · closer to screen {p['head_forward_pct']}% · head down {p['head_down_pct']}% of the time")
        lines.append(f"Very still {p['still_pct']}% of the time")
        cl = change_line(p.get("change"))
        if cl:
            lines.append(cl)
    return lines


# ---------- the tracker: arrival, breaks, reminders ----------
class Tracker:
    """Call tick() every few seconds. It returns reminders for the UI to show."""

    def __init__(self, cfg, now=time.time, idle=idle_seconds):
        self.cfg = cfg
        self.now = now
        self.idle = idle
        self.lock = threading.Lock()
        self.at_desk = False
        self.last_active = 0.0
        self.away_since = None
        self.work_since = None        # start of the current unbroken work stretch
        self.position = "sit"
        self.position_since = None
        self.snooze_until = {"break": 0, "position": 0, "posture": 0}
        self.open_prompt = None
        self.paused_until = 0
        self.day = None
        self.log = None
        self.minute_buf = (None, [])   # webcam measurements of the minute in progress
        self.raised_side = None
        self.since = {}               # when the webcam first saw "raised" / "still" / "down" in the current run
        self.seen_at = 0.0            # last time the webcam saw your face
        self.on_position = None       # called with the new position when the webcam notices a switch
        self.cooldown_until = 0
        self.on_lunch = None           # called with (start, end) when a lunch break ends
        self.on_arrive = None          # called with the time when an arrival is registered

    # -- log helpers --
    def _ensure_day(self, ts):
        day = dt.date.fromtimestamp(ts).isoformat()
        if day != self.day:
            if self.log:
                save_day(self.log)
            self.day = day
            self.log = load_day(day)
        return self.log

    def event(self, etype, **kw):
        with self.lock:
            ts = self.now()
            log = self._ensure_day(ts)
            log["events"].append({"t": etype, "ts": ts, **kw})
            save_day(log)

    def answer(self, kind, answer):
        """The user pressed a button on a reminder."""
        ts = self.now()
        self.open_prompt = None
        self.cooldown_until = ts + 5 * 60   # never two prompts back to back
        self.event("reminder", kind=kind, answer=answer)
        if answer == "snoozed":
            self.snooze_until[kind] = ts + self.cfg["snooze_min"] * 60
        elif kind == "break":
            # Done or skipped both restart the clock, so it doesn't nag every tick.
            self.work_since = ts
        elif kind == "position":
            if answer == "done":
                self.position = "stand" if self.position == "sit" else "sit"
                self.event("position", to=self.position)
            self.position_since = ts
        elif kind in ("posture", "still", "head_down"):
            self.snooze_until["posture"] = ts + 20 * 60
        elif kind == "arrive" and answer == "done":
            self.event("checkin_opened")

    def set_position(self, pos):
        if pos != self.position:
            self.position = pos
            self.position_since = self.now()
            self.event("position", to=pos)

    def seen(self, ts):
        """The webcam saw you: you're at the desk even if you aren't touching anything."""
        self.seen_at = ts

    def camera_position(self, pos):
        """The webcam noticed a switch between sitting and standing."""
        if pos == self.position:
            return
        self.set_position(pos)
        if self.open_prompt == "position":           # the reminder has done its job
            self.open_prompt = None
            self.cooldown_until = self.now() + 5 * 60
            self.event("reminder", kind="position", answer="done")
        if self.on_position:
            self.on_position(pos)

    def _close_minute(self):
        """Store the finished minute's median webcam values. Call with the lock held."""
        key, rows = self.minute_buf
        self.minute_buf = (None, [])
        if key and rows and self.log and self.log["date"] == key[0]:
            self.log.setdefault("track", {})[key[1]] = {"p": key[2], **medians(rows, nd=2)}

    def posture_sample(self, sample, values=None):
        """sample: flags for one frame. values: its measurements, if the face was toward the screen."""
        with self.lock:
            t = dt.datetime.fromtimestamp(sample["ts"])
            key = (t.date().isoformat(), t.strftime("%H:%M"), self.position)
            if key != self.minute_buf[0]:
                self._close_minute()           # before _ensure_day, which may switch to a new day's log
                self.minute_buf = (key, [])
            log = self._ensure_day(sample["ts"])
            log["posture"].append(sample)
            if values and not sample.get("turned"):
                self.minute_buf[1].append(values)
        self.raised_side = sample.get("raised") or self.raised_side
        flags = {"raised": bool(sample.get("raised"))}
        if sample.get("ok"):
            flags.update(still=not sample.get("moved", True), down=bool(sample.get("down")))
        for k, on in flags.items():
            if on:
                self.since.setdefault(k, sample["ts"])
            else:
                self.since.pop(k, None)

    def _lasted(self, k, ts):
        """Seconds the webcam has seen this without a pause."""
        return ts - self.since[k] if k in self.since else 0

    def tick(self):
        cfg = self.cfg
        ts = self.now()
        idle = self.idle()
        if idle is None or idle < 0:        # the OS didn't answer: don't guess that you're active
            self.idle_errors = getattr(self, "idle_errors", 0) + 1
            return None
        # Reading without touching anything isn't a break: the webcam still sees you. After 30 minutes the
        # mouse and keyboard decide again, in case it mistakes something for a face.
        if idle < 30 * 60 and 0 <= ts - self.seen_at < idle:
            idle = ts - self.seen_at
        active = idle < (90 if cfg["camera_enabled"] else 60)
        out = None
        with self.lock:
            log = self._ensure_day(ts)
            if active:
                m = dt.datetime.fromtimestamp(ts).strftime("%H:%M")
                log["minutes"][m] = {"a": 1, "p": self.position}
        hour = dt.datetime.fromtimestamp(ts).hour
        in_day = cfg["workday"][0] <= hour < cfg["workday"][1]

        if active:
            gap = ts - self.last_active if self.last_active else None
            first_today = hour >= cfg.get("day_start_hour", 4) and not any(
                e["t"] == "arrive" and dt.datetime.fromtimestamp(e["ts"]).hour >= cfg.get("day_start_hour", 4) for e in self.log["events"])
            if first_today or (gap is not None and gap >= cfg["arrival_gap_hours"] * 3600):
                self.event("arrive")
                if self.on_arrive:
                    try:
                        self.on_arrive(ts)
                    except Exception as e:
                        print("on_arrive:", e)
                self.last_active = ts - idle
                self.work_since = ts
                self.position_since = ts
                self.away_since = None
                if in_day and first_today:
                    out = {"kind": "arrive"}
            # Computer asleep or helper paused: no ticks came in, so the gap since the last input is the break.
            gap_now = ts - idle - self.last_active if self.last_active else 0
            if self.away_since is None and cfg["natural_break_min"] * 60 <= gap_now < cfg["arrival_gap_hours"] * 3600:
                self.away_since = self.last_active
            if self.away_since is not None:
                dur = ts - idle - self.away_since
                if dur >= cfg["natural_break_min"] * 60:
                    e = {"t": "break_end", "ts": ts, "dur": round(dur)}
                    lunch = is_lunch(e, cfg) and not any(x["t"] == "break_end" and x.get("lunch") for x in self.log["events"])
                    self.event("break_end", dur=round(dur), natural=True, lunch=lunch)
                    if lunch and self.on_lunch:
                        try:
                            self.on_lunch(ts - dur, ts)
                        except Exception as ex:
                            print("on_lunch:", ex)
                    self.work_since = ts - idle
                self.away_since = None
            self.at_desk = True
            self.last_active = ts - idle
            if self.work_since is None:
                self.work_since = ts
            if self.position_since is None:
                self.position_since = ts
        else:
            if self.at_desk and self.away_since is None and idle >= cfg["natural_break_min"] * 60:
                self.away_since = ts - idle
            if idle >= cfg["arrival_gap_hours"] * 3600:
                self.at_desk = False

        if out or not active or not in_day or self.open_prompt or ts < self.paused_until or ts < self.cooldown_until:
            if out:
                self.open_prompt = out["kind"]
            return out
        if ts - self.work_since >= cfg["break_every_min"] * 60 and ts >= self.snooze_until["break"]:
            out = {"kind": "break", "minutes": round((ts - self.work_since) / 60)}
        elif cfg["position_every_min"] and ts - self.position_since >= cfg["position_every_min"] * 60 and ts >= self.snooze_until["position"]:
            out = {"kind": "position", "to": "stand" if self.position == "sit" else "sit"}
        elif cfg["posture_nudges"] and cfg["camera_enabled"] and self._lasted("raised", ts) >= 180 and ts >= self.snooze_until["posture"]:
            out = {"kind": "posture", "side": self.raised_side}
            self.since.pop("raised")
        elif cfg["posture_nudges"] and cfg["camera_enabled"] and self._lasted("still", ts) >= cfg["still_nudge_min"] * 60 and ts >= self.snooze_until["posture"]:
            out = {"kind": "still", "minutes": cfg["still_nudge_min"]}
            self.since.pop("still")
        elif cfg["posture_nudges"] and cfg["camera_enabled"] and self._lasted("down", ts) >= cfg["down_nudge_min"] * 60 and ts >= self.snooze_until["posture"]:
            out = {"kind": "head_down"}
            self.since.pop("down")
        if out:
            self.open_prompt = out["kind"]
        return out

    def flush(self):
        with self.lock:
            if self.log:
                save_day(self.log)


# ---------- local data endpoint for the app ----------
def list_summaries(since=None):
    out = []
    for name in sorted(os.listdir(DAYS)):
        if not name.endswith(".json"):
            continue
        day = name[:-5]
        if since and day < since:
            continue
        try:
            out.append(summarize(load_day(day)))
        except Exception as e:
            out.append({"date": day, "error": str(e)})
    return out


def serve(cfg, tracker):
    origins = cfg.get("allowed_origins") or ["*"]

    class H(BaseHTTPRequestHandler):
        def _cors(self):
            o = self.headers.get("Origin")
            if "*" in origins:
                self.send_header("Access-Control-Allow-Origin", "*")
            elif o in origins:
                self.send_header("Access-Control-Allow-Origin", o)
                self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Private-Network", "true")
            self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "*")

        def do_OPTIONS(self):
            self.send_response(204)
            self._cors()
            self.end_headers()

        def do_GET(self):
            from urllib.parse import urlparse, parse_qs
            u = urlparse(self.path)
            q = parse_qs(u.query)
            if u.path == "/days":
                tracker.flush()
                body = {"days": list_summaries((q.get("since") or [None])[0])}
            elif u.path == "/status":
                body = {"ok": True, "app": "neck-lab-desk", "version": 1, "at_desk": tracker.at_desk,
                        "position": tracker.position, "camera": cfg["camera_enabled"]}
            else:
                self.send_response(404)
                self._cors()
                self.end_headers()
                return
            data = json.dumps(body).encode()
            self.send_response(200)
            self._cors()
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", cfg["port"]), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


# ---------- push summaries to the private GitHub data repo (optional) ----------
def gh_push(cfg, days_back=14):
    """Merge recent day summaries into data/desk.json in the user's data repo,
    so the phone sees them without opening the app on this computer."""
    import urllib.request, urllib.error, base64
    repo, tok = cfg.get("github_repo"), cfg.get("github_token")
    if not repo or not tok:
        return "off"
    url = f"https://api.github.com/repos/{repo}/contents/data/desk.json"
    hdr = {"Authorization": "Bearer " + tok, "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "neck-lab-desk"}
    def call(method, body=None):
        req = urllib.request.Request(url, method=method, headers=hdr, data=json.dumps(body).encode() if body else None)
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.load(r)
    try:
        cur = call("GET")
        remote = json.loads(base64.b64decode(cur["content"]).decode()) if cur.get("content") else {}
        sha = cur["sha"]
        if not cur.get("content") and cur.get("size"):     # GitHub leaves the content out above 1 MB
            req = urllib.request.Request(url, headers={**hdr, "Accept": "application/vnd.github.raw+json"})
            with urllib.request.urlopen(req, timeout=60) as r:
                remote = json.load(r)
    except urllib.error.HTTPError as e:
        if e.code != 404:
            return f"error {e.code}"
        remote, sha = {}, None
    items = remote.get("items", {})
    since = (dt.date.today() - dt.timedelta(days=days_back)).isoformat()
    changed = False
    for s in list_summaries(since):
        if s.get("error"):
            continue
        key = "h" + s["date"]
        old = dict(items.get(key) or {})
        old.pop("_u", None); old.pop("id", None)
        if old != s:
            items[key] = {**s, "id": key, "_u": int(time.time() * 1000)}
            changed = True
    if not changed:
        return "up to date"
    body = {"message": "Desk helper summaries", "content": base64.b64encode(json.dumps({"items": items, "deleted": remote.get("deleted", {})}).encode()).decode()}
    if sha:
        body["sha"] = sha
    try:
        call("PUT", body)
        return "pushed"
    except urllib.error.HTTPError as e:
        return f"error {e.code}"
