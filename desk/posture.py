"""Optional webcam posture tracking, processed on this computer.

A camera on top of the monitor sees you from the front. MediaPipe finds the
ears, nose and shoulders in each frame; the numbers are compared with your own
calibration (sitting tall and relaxed). No pictures are saved.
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
    }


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

    def calibrate(self, seconds=8, show=True):
        """Sit tall and relaxed, looking at the screen. Returns the baseline."""
        import cv2
        samples = []
        end = time.time() + seconds
        while time.time() < end:
            f, frame = self.read()
            samples.append(f)
            if show and frame is not None:
                txt = "Sit tall and relaxed, look at the screen" if f else "Can't see your ears and shoulders"
                cv2.putText(frame, txt, (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 200, 255), 2)
                cv2.imshow("Neck Lab calibration", frame)
                cv2.waitKey(1)
        if show:
            cv2.destroyAllWindows()
        return baseline(samples)

    def loop(self, tracker, is_active):
        """Sample every few seconds while you're at the computer; camera off when you're away."""
        th = dict(THRESH, **(self.cfg.get("thresholds") or {}))
        while not self.stop.is_set():
            if self.cfg.get("camera_enabled") and is_active():
                try:
                    f, _ = self.read()
                    s = classify(f, self.cfg.get("calibration"), th)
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
