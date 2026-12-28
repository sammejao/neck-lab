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
assert s["arrival"] == "08:10" and s["breaks"] >= 1
assert any(k == "posture" for _, k in shown)
# posture math with a fake face matrix and landmarks: camera 1280x720, face 80 cm away in MediaPipe's own scale
import math
def frame(r_up=0.0, l_up=0.0, head=0.0, dist=80.0, roll=0.0, pitch=0.0, yaw=0.0, reach=0.0):
    """Shoulders 18 cm below the ears and 36 cm apart, moved by the given cm / degrees."""
    a, b, c = (math.radians(x) for x in (pitch, yaw, roll))
    ca, sa, cb, sb, cc, sc = math.cos(a), math.sin(a), math.cos(b), math.sin(b), math.cos(c), math.sin(c)
    M = [[cc * cb, cc * sb * sa - sc * ca, cc * sb * ca + sc * sa, 0],
         [sc * cb, sc * sb * sa + cc * ca, sc * sb * ca - cc * sa, 0],
         [-sb, cb * sa, cb * ca, -dist], [0, 0, 0, 1]]
    ppc = 360 / math.tan(math.radians(posture.FACE_VFOV / 2)) / dist
    P = lambda x, y: types.SimpleNamespace(x=(640 + x * ppc) / 1280, y=(360 - y * ppc) / 720, visibility=0.9)
    lm = [P(0, 0)] * 13
    lm[posture.L_EAR], lm[posture.R_EAR] = P(8, head), P(-8, head)
    lm[posture.L_SH], lm[posture.R_SH] = P(18, -18 + l_up), P(-18, -18 + r_up)
    lm += [P(20, -40), P(-20 - reach, -40)]              # left and right elbow
    return posture.measure(M, lm, 1280, 720)
near = lambda a, b, tol=0.05: abs(a - b) < tol
f0 = frame()
assert near(f0["gr"], 18) and near(f0["gl"], 18) and near(f0["sh"], 0), f0
f = frame(r_up=2, roll=5, pitch=12, yaw=8)
assert near(f["gr"], 16) and near(f["gl"], 18) and near(f["sh"], math.degrees(math.atan2(2, 36))), f
assert near(f["roll"], 5) and near(f["pitch"], 12) and near(f["yaw"], 8), f
assert near(frame(dist=60)["gr"], 18) and near(frame(dist=60)["dist"] / f0["dist"], 0.75)      # leaning in changes distance only
C = lambda **k: posture.classify(frame(**k), f0)
assert C(r_up=2)["raised"] == "right" and C(l_up=2)["raised"] == "left" and C(r_up=2, l_up=2)["raised"] == "both"
assert C(head=-2)["raised"] is False                   # the head sank, the shoulders didn't rise
assert C(dist=65)["forward"] and not C(dist=75)["forward"]
assert C(r_up=2.5)["right_high"] and C(l_up=2.5)["left_high"] and C(pitch=12)["down"] and C(roll=-6)["tilted"]
assert near(frame(reach=6)["er"], 8, 0.1) and frame(reach=80)["er"] is None        # elbow out to the side, then outside the picture
assert C(r_up=2.5)["lvl"] == "right" and "lvl" not in C()
assert C(yaw=40)["turned"] == "left" and C(yaw=-40)["turned"] == "right" and "raised" not in C(yaw=40)
assert "raised" not in posture.classify(f0, None)      # nothing to compare with yet
print("ok posture math")
# local endpoint
srv = core.serve(cfg, tr)
import urllib.request, json
d = json.load(urllib.request.urlopen(f"http://127.0.0.1:{cfg['port']}/days?since=2026-12-01"))
print("endpoint days:", [x["date"] for x in d["days"]])
srv.shutdown()


def test_change_through_work_blocks():
    """Two 60-minute blocks, a 10-minute break between. The right shoulder creeps up 3 cm and the head goes 20% closer in each."""
    c5 = dict(cfg); clk = {"t": dt.datetime(2026, 12, 21, 9, 0).timestamp()}
    t5 = core.Tracker(c5, now=lambda: clk["t"], idle=lambda: 0)
    block = posture.BlockStart()
    for _ in range(2):
        for i in range(60 * 12):
            k = i / (60 * 12)
            f = frame(r_up=3 * k, dist=80 * (1 - 0.2 * k), reach=80 if k > 0.7 else 0)
            s5 = posture.classify(f, block.add(clk["t"], f, t5.position)); s5["ts"] = clk["t"]
            t5.posture_sample(s5, f)
            clk["t"] += 5
        clk["t"] += 600
    t5.flush()
    s5 = core.summarize(core.load_day("2026-12-21"))
    p, c = s5["posture"], s5["posture"]["change"]
    print("change:", c["blocks"], c["start"], [(b["from"], b["n"], b["d"]) for b in c["bins"]])
    print(core.change_line(c)); print("track:", s5["track"][:2])
    assert c["blocks"] == 2 and [b["from"] for b in c["bins"]] == [6, 15, 30, 45]
    last = c["bins"][-1]["d"]
    assert -2.8 < last["gr"] < -2.2 and abs(last["gl"]) < 0.1 and last["sh"] > 3 and -18 < last["dist_pct"] < -14
    assert last["er"] is None and abs(c["bins"][0]["d"]["er"]) < 0.1
    assert p["right_raised_pct"] > 30 and p["left_raised_pct"] == 0 and p["head_forward_pct"] > 25
    assert len(json.dumps(s5["track"])) < 1000


def test_webcam_presence_and_position():
    c6 = dict(cfg, camera_enabled=True, break_every_min=999); clk = {"t": dt.datetime(2026, 12, 22, 9, 0).timestamp()}; idl = {"s": 1}
    t6 = core.Tracker(c6, now=lambda: clk["t"], idle=lambda: idl["s"])
    kinds = []
    def go(minutes, typing, seen):
        for i in range(minutes * 12):
            clk["t"] += 5; idl["s"] = 1 if typing else idl["s"] + 5
            if seen and i % 12 == 0: t6.seen(clk["t"])
            r = t6.tick()
            if r: kinds.append(r["kind"]); (r["kind"] != "position") and t6.answer(r["kind"], "done")
    breaks = lambda: sum(e["t"] == "break_end" for e in t6.log["events"])
    go(5, True, True); go(10, False, True); go(1, True, True)
    assert breaks() == 0                                   # reading for 10 minutes, still seen: no break
    go(6, False, False); go(1, True, True)
    assert breaks() == 1                                   # really gone for 6 minutes
    go(30, True, True)
    assert kinds[-1] == "position" and t6.open_prompt == "position"
    got = []; t6.on_position = got.append
    t6.camera_position("stand"); t6.camera_position("stand")
    assert got == ["stand"] and t6.position == "stand" and t6.open_prompt is None
    assert core.summarize(t6.log)["reminders"]["position"]["done"] == 1


def test_old_settings_turn_the_webcam_on_once():
    core.save_config({"camera_enabled": False, "break_every_min": 33})
    c = core.load_config(); assert c["camera_enabled"] and c["break_every_min"] == 33 and c["camera_news"]
    c.pop("camera_news"); c["camera_enabled"] = False; core.save_config(c)
    assert core.load_config()["camera_enabled"] is False   # turned off by hand stays off


def test_old_days_still_summarize():
    s6 = core.posture_summary([{"ok": True, "raised": True, "tilt": 2.0, "moved": False}, {"ok": True}])
    assert s6["shoulders_raised_pct"] == 100 and s6["still_pct"] == 50
    assert core.posture_change({}) is None and core.posture_typical({}) is None


def test_still_and_down_nudges():
    import posture
    cfg = dict(core.DEFAULTS, camera_enabled=True, break_every_min=999, position_every_min=0, workday=[0, 24])
    t = [1_800_000_000.0]
    tr = core.Tracker(cfg, now=lambda: t[0], idle=lambda: 0)
    tr.tick()
    tr.open_prompt = None; tr.cooldown_until = 0
    f = frame()
    assert posture.moved(f, None) and not posture.moved(f, dict(f)) and posture.moved(f, dict(f, roll=6))
    for i in range(22):                 # one look a minute
        tr.posture_sample({"ok": True, "moved": False, "ts": t[0]}); t[0] += 60
    r = tr.tick()
    assert r and r["kind"] == "still", r
    tr.answer("still", "done")
    assert "still" not in tr.since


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
