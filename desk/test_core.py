"""Simulated workday: checks arrival, natural breaks, reminders and the summary."""
import os, sys, tempfile, datetime as dt, types
tmp = tempfile.mkdtemp()
os.environ["HOME"] = tmp; os.environ["USERPROFILE"] = tmp
sys.path.insert(0, os.path.dirname(__file__))
import core, posture
core.HOME = os.path.join(tmp, ".neck-lab"); core.DAYS = os.path.join(core.HOME, "days"); core.CONFIG_PATH = os.path.join(core.HOME, "config.json")
cfg = core.load_config(); cfg["camera_enabled"] = True
clock = {"t": dt.datetime(2026, 12, 10, 8, 0).timestamp()}
idle = {"s": 99999}
tr = core.Tracker(cfg, now=lambda: clock["t"], idle=lambda: idle["s"])
shown = []
def run(minutes, active=True, answer=None):
    for _ in range(minutes * 12):
        clock["t"] += 5
        if active: idle["s"] = 1
        else: idle["s"] += 5
        r = tr.tick()
        if r:
            shown.append((dt.datetime.fromtimestamp(clock["t"]).strftime("%H:%M"), r["kind"]))
            tr.answer(r["kind"], answer or "done")
run(10, active=False)          # night, computer on
run(45)                        # arrive 08:10, work
run(5, active=False)           # natural 5-min break
run(50, answer="snoozed")
run(20)
idle["s"] = 1
for i in range(60):            # posture: shoulders raised for 5 min
    clock["t"] += 5; tr.posture_sample({"ts": clock["t"], "ok": True, "raised": True, "right_high": i % 2 == 0, "tilt": 3})
    r = tr.tick()
    if r: shown.append((dt.datetime.fromtimestamp(clock["t"]).strftime("%H:%M"), r["kind"])); tr.answer(r["kind"], "done")
tr.flush()
s = core.summarize(core.load_day("2026-12-10"))
print("prompts:", shown)
print({k: s[k] for k in ["arrival", "active_min", "sit_min", "stand_min", "breaks", "break_min", "longest_stretch_min", "warmup_done"]})
print("reminders:", s["reminders"]); print("posture:", s["posture"]); print("timeline keys:", list(s["timeline"])[:4])
assert s["arrival"] == "08:10" and s["breaks"] >= 1 and s["warmup_done"]
assert any(k == "posture" for _, k in shown)
# posture math with fake landmarks
L = lambda x, y: types.SimpleNamespace(x=x, y=y, visibility=0.9)
def lms(sh_y=0.7, r_sh_y=None, ear_y=0.4, ear_gap=0.12):
    a = [L(0.5, 0.45)] * 13
    a[posture.NOSE] = L(0.5, ear_y + 0.05); a[posture.L_EAR] = L(0.5 + ear_gap / 2, ear_y); a[posture.R_EAR] = L(0.5 - ear_gap / 2, ear_y)
    a[posture.L_SH] = L(0.65, sh_y); a[posture.R_SH] = L(0.35, r_sh_y if r_sh_y is not None else sh_y); return a
base = posture.baseline([posture.features(lms(), 640, 480)] * 6)
print("relaxed:", posture.classify(posture.features(lms(), 640, 480), base))
print("shoulders up:", posture.classify(posture.features(lms(sh_y=0.62), 640, 480), base))
print("right high:", posture.classify(posture.features(lms(r_sh_y=0.66), 640, 480), base))
print("forward:", posture.classify(posture.features(lms(ear_gap=0.15), 640, 480), base))
# local endpoint
srv = core.serve(cfg, tr)
import urllib.request, json
d = json.load(urllib.request.urlopen(f"http://127.0.0.1:{cfg['port']}/days?since=2026-12-01"))
print("endpoint days:", [x["date"] for x in d["days"]])
srv.shutdown()


def test_still_and_down_nudges():
    import posture
    cfg = dict(core.DEFAULTS, camera_enabled=True, break_every_min=999, position_every_min=0, workday=[0, 24])
    t = [1_800_000_000.0]
    tr = core.Tracker(cfg, now=lambda: t[0], idle=lambda: 0)
    tr.tick()
    tr.open_prompt = None; tr.cooldown_until = 0
    f = {"neck": 1, "face": 1, "nose_drop": 0.2, "sh_diff": 0, "tilt": 0, "sw": 100, "cx": 1, "cy": 1}
    assert posture.moved(f, None) and not posture.moved(f, dict(f)) and posture.moved(f, dict(f, tilt=6))
    n = int(20 * 60 / cfg["camera_interval_s"]) + 1
    for i in range(n):
        tr.posture_sample({"ok": True, "moved": False, "ts": t[0]})
    t[0] += 60
    r = tr.tick()
    assert r and r["kind"] == "still", r
    tr.answer("still", "done")
    assert tr.still_streak == 0


def test_midnight_sleep_and_bad_idle():
    c2 = dict(cfg); clk = {"t": dt.datetime(2026, 12, 11, 23, 50).timestamp()}; idl = {"s": 1}
    t2 = core.Tracker(c2, now=lambda: clk["t"], idle=lambda: idl["s"])
    def go(minutes, s):
        for _ in range(minutes * 12):
            clk["t"] += 5
            idl["s"] = s if s is None else (s if s < 60 else idl["s"] + 5)
            r = t2.tick()
            if r: t2.answer(r["kind"], "done")
    go(20, 1)                       # active across midnight: not an arrival
    go(60, None)                    # idle reading fails: nothing counted as active
    clk["t"] = dt.datetime(2026, 12, 12, 8, 0).timestamp(); idl["s"] = 5 * 3600
    go(1, 1)                        # computer woke from sleep at 08:00
    go(50, 1); clk["t"] += 15 * 60  # asleep 15 min, no ticks
    go(30, 1)
    t2.flush()
    s2 = core.summarize(core.load_day("2026-12-12"))
    print("midnight/sleep:", {k: s2[k] for k in ["arrival", "breaks", "longest_stretch_min", "active_min"]})
    assert s2["arrival"] == "08:00", s2["arrival"]
    assert s2["breaks"] == 1 and s2["longest_stretch_min"] <= 52, s2
    assert s2["active_min"] < 120
    print("ok test_midnight_sleep_and_bad_idle")


def test_today_lines_and_arrival_hook():
    c3 = dict(cfg); clk = {"t": dt.datetime(2026, 12, 14, 7, 0).timestamp()}; idl = {"s": 9 * 3600}
    t3 = core.Tracker(c3, now=lambda: clk["t"], idle=lambda: idl["s"])
    got = []
    t3.on_arrive = got.append
    t3.tick()
    print("before:", core.today_lines(t3))
    clk["t"] = dt.datetime(2026, 12, 14, 7, 50).timestamp()
    for _ in range(12 * 25):
        clk["t"] += 5; idl["s"] = 1; r = t3.tick()
        if r: t3.answer(r["kind"], "done")
    lines = core.today_lines(t3)
    print("today:", lines)
    assert len(got) == 1 and lines[0].startswith("Arrived 07:50"), (got, lines)
    assert any("Since last break" in l for l in lines)
    print("ok test_today_lines_and_arrival_hook")


def test_lunch():
    c4 = dict(cfg); clk = {"t": dt.datetime(2026, 12, 16, 8, 0).timestamp()}; idl = {"s": 9 * 3600}
    t4 = core.Tracker(c4, now=lambda: clk["t"], idle=lambda: idl["s"])
    def go(minutes, active):
        for _ in range(minutes * 12):
            clk["t"] += 5
            idl["s"] = 1 if active else idl["s"] + 5
            r = t4.tick()
            if r: t4.answer(r["kind"], "done")
    seen = []
    t4.on_lunch = lambda a, b: seen.append((a, b))
    go(60, True); go(5, False); go(170, True)   # 08:00-09:00, short break, work to ~11:55
    idl["s"] = 0; go(80, False)                  # lunch, mouse untouched 80 min
    go(60, True)
    t4.flush()
    s4 = core.summarize(core.load_day("2026-12-16"))
    print("lunch:", s4["lunch"], "breaks:", s4["breaks"], core.today_lines(t4))
    assert s4["lunch"] and s4["lunch"]["min"] >= 78 and s4["breaks"] == 1 and len(seen) == 1
    assert s4["arrival"] == "08:00"


if __name__ == "__main__":
    for k, v in list(globals().items()):
        if k.startswith("test_"):
            v(); print("ok", k)
