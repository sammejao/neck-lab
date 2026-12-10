"""Optional webcam posture tracking, processed on this computer.

A camera on top of the monitor sees you from the front. MediaPipe finds the
ears, nose and shoulders in each frame. No pictures are saved.

What the research supports, and so what this tracks:
- There is no single correct posture (Slater et al., JOSPT 2019). Sitting "tall"
  is itself muscle work. So the reference is you sitting relaxed and supported,
  and only large, sustained drifts from it count.
- Sustained static load without rest gaps in the upper trapezius is the best
  supported mechanism for office neck-shoulder pain (Veiersted et al. 1993;
  low task variation RR 1.27 in the Jun et al. 2017 meta-analysis). So the main
  signal is how long you stay still, not the exact angle.
- Raised shoulders and head held down are tracked as sustained streaks only.
  Neck flexion over 20 degrees for most of the day showed only a non-significant
  trend in the best cohort (Ariens et al. 2001), so it is a nudge about the
  screen, never an alarm.
"""
import math, os, time, threading, statistics, urllib.request

MODEL_URL = "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/latest/pose_landmarker_lite.task"
NOSE, L_EAR, R_EAR, L_SH, R_SH = 0, 7, 8, 11, 12

# How far from your calibration counts as a change. Educated guesses, adjustable in config.
THRESH = {"raised": 0.12, "forward": 0.10, "down": 0.10, "right_high": 0.05, "tilt_deg": 7.0}


def features(lm, w, h):
    """Posture numbers from one frame's landmarks (normalised 0-1 coordinates)."""
    def p(i):
        return (lm[i].x * w, lm[i].y * h, getattr(lm[i], "visibility", 1.0) or 0.0)
    nose, le, re, ls, rs = p(NOSE), p(L_EAR), p(R_EAR), p(L_SH), p(R_SH)
    if min(le[2], re[2], ls[2], rs[2]) < 0.5:
        return None
    sw = math.dist(ls[:2], rs[:2])
    if sw < 20:
        return None
    sh_mid_y = (ls[1] + rs[1]) / 2
    ear_mid_y = (le[1] + re[1]) / 2
    # The person's right side is on the image's left. Angles are positive when the right side is higher.
    sh_angle = math.degrees(math.atan2(ls[1] - rs[1], ls[0] - rs[0]))
    ear_angle = math.degrees(math.atan2(le[1] - re[1], le[0] - re[0]))
    return {
        "neck": (sh_mid_y - ear_mid_y) / sw,          # smaller = shoulders up toward the ears (or head dropped)
        "face": math.dist(le[:2], re[:2]) / sw,       # larger = head closer to the screen than the shoulders
        "nose_drop": (nose[1] - ear_mid_y) / sw,      # larger = head tipped down
        "sh_diff": (ls[1] - rs[1]) / sw,              # positive = right shoulder higher
        "tilt": ear_angle - sh_angle,                 # head tilt relative to the shoulders
        "sw": sw,
        "cx": (ls[0] + rs[0]) / 2 / sw,               # body position, for movement detection
        "cy": sh_mid_y / sw,
    }


MOVE = {"pos": 0.12, "tilt": 4.0, "nose": 0.06}   # change between samples that counts as moving


def moved(f, prev):
    """True if head or body shifted noticeably since the previous sample."""
    if not f or not prev:
        return True
    return (math.hypot(f["cx"] - prev["cx"], f["cy"] - prev["cy"]) > MOVE["pos"]
            or abs(f["tilt"] - prev["tilt"]) > MOVE["tilt"]
            or abs(f["nose_drop"] - prev["nose_drop"]) > MOVE["nose"])


SETUP_STEPS = [
    "Reference posture: relaxed and supported, not 'tall'",
    "1. Forearms rest on the desk or armrests, shoulders dropped",
    "2. Keyboard and mouse 10-15 cm from the desk edge",
    "3. Top of the screen at or a little below eye level",
    "4. Screen about an arm's length away",
    "5. Feet flat (sitting) or weight on both feet (standing)",
    "6. Breathe out, let the shoulders sink, look at the screen",
]


def classify(f, base, th=THRESH):
    if not f or not base:
        return {"ok": bool(f)}
    return {
        "ok": True,
        "raised": f["neck"] < base["neck"] * (1 - th["raised"]),
        "forward": f["face"] > base["face"] * (1 + th["forward"]),
        "down": f["nose_drop"] > base["nose_drop"] + th["down"],
        "right_high": f["sh_diff"] > base["sh_diff"] + th["right_high"],
        "tilted": abs(f["tilt"] - base["tilt"]) > th["tilt_deg"],
        "tilt": round(f["tilt"] - base["tilt"], 1),
        "neck": round(f["neck"], 3),
    }


def baseline(samples):
    keys = ["neck", "face", "nose_drop", "sh_diff", "tilt"]
    good = [s for s in samples if s]
    if len(good) < 5:
        return None
    return {k: statistics.median(s[k] for s in good) for k in keys}


class Camera:
    def __init__(self, cfg, home):
        self.cfg = cfg
        self.model_path = os.path.join(home, "pose_landmarker_lite.task")
        self.cap = None
        self.det = None
        self.stop = threading.Event()

    def _load(self):
        import cv2
        from mediapipe.tasks.python import vision, BaseOptions
        if not os.path.exists(self.model_path):
            urllib.request.urlretrieve(MODEL_URL, self.model_path)
        if self.det is None:
            self.det = vision.PoseLandmarker.create_from_options(
                vision.PoseLandmarkerOptions(base_options=BaseOptions(model_asset_path=self.model_path)))
        if self.cap is None:
            self.cap = cv2.VideoCapture(self.cfg.get("camera_index", 0))

    def release(self):
        if self.cap is not None:
            self.cap.release()
            self.cap = None

    def read(self):
        """One frame -> (features or None, frame)."""
        import cv2, mediapipe as mp
        self._load()
        ok, frame = self.cap.read()
        if not ok:
            return None, None
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        res = self.det.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb))
        if not res.pose_landmarks:
            return None, frame
        h, w = frame.shape[:2]
        return features(res.pose_landmarks[0], w, h), frame

    def calibrate(self, seconds=8, prep=12, show=True):
        """Show the setup checklist for `prep` seconds, then record the relaxed reference."""
        import cv2
        samples = []
        start = time.time()
        end = start + prep + seconds
        while time.time() < end:
            f, frame = self.read()
            left = start + prep - time.time()
            if left <= 0:
                samples.append(f)
            if show and frame is not None:
                lines = SETUP_STEPS if left > 0 else ["Recording... stay relaxed and keep working normally"]
                if left > 0:
                    lines = lines + [f"Starting in {int(left) + 1} s"]
                if not f:
                    lines = lines + ["Can't see your ears and shoulders: check camera angle and light"]
                for i, t in enumerate(lines):
                    cv2.putText(frame, t, (14, 30 + 26 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 4)
                    cv2.putText(frame, t, (14, 30 + 26 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 220, 255), 1)
                cv2.imshow("Neck Lab reference posture", frame)
                cv2.waitKey(1)
        if show:
            cv2.destroyAllWindows()
        return baseline(samples)

    def loop(self, tracker, is_active):
        """Sample every few seconds while you're at the computer; camera off when you're away."""
        th = dict(THRESH, **(self.cfg.get("thresholds") or {}))
        prev = None
        while not self.stop.is_set():
            if self.cfg.get("camera_enabled") and is_active():
                try:
                    f, _ = self.read()
                    pos = getattr(tracker, "position", "sit")
                    base = self.cfg.get("calibration_stand") if pos == "stand" and self.cfg.get("calibration_stand") else self.cfg.get("calibration")
                    s = classify(f, base, th)
                    if f:
                        s["moved"] = moved(f, prev)
                        prev = f
                    s["ts"] = time.time()
                    tracker.posture_sample(s)
                except Exception as e:
                    print("camera:", e)
                    self.release()
                    time.sleep(30)
            else:
                self.release()
            self.stop.wait(self.cfg.get("camera_interval_s", 5))
        self.release()
