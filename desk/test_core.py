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


if __name__ == "__main__":
    for k, v in list(globals().items()):
        if k.startswith("test_"):
            v(); print("ok", k)
