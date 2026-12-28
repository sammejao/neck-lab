"""Optional webcam posture tracking, processed on this computer.

A camera on top of the monitor sees you from the front. MediaPipe finds the
face and shoulders in each frame. No pictures are saved.

There is no reference pose to record. Two comparisons are made instead:
- Change: each work block is compared with its own start (minutes 1-6 after you
  sit down or switch between sitting and standing). This is the main result.
- Level: shoulders and head level, screen 50-100 cm away (OSHA computer
  workstation guidance). There is no single correct posture (Slater et al.,
  JOSPT 2019), so this is a rough yardstick, not a target to hold.

What the numbers are:
- Angles (head tilt, nod, turn, shoulder line) come straight from the landmarks.
  On two test photos turned by known angles, head tilt was within 0.3 degrees and
  the shoulder line within 1.5. Distance changes were within 3 percent.
- A camera sees where the shoulder is, not whether the muscle is relaxed.
- Centimetres assume an average adult face. The distance to the screen also
  depends on the camera's field of view, so trust its change in percent more
  than the value itself.
- The camera has to stay where it is. Moving it looks like a posture change.
"""
import math, os, time, threading, statistics, urllib.request

MODELS = "https://storage.googleapis.com/mediapipe-models/"
# "heavy" is about three times steadier than "lite" on the shoulder line, and one frame still takes ~0.1 s.
POSE_URL = MODELS + "pose_landmarker/pose_landmarker_heavy/float16/latest/pose_landmarker_heavy.task"
FACE_URL = MODELS + "face_landmarker/face_landmarker/float16/latest/face_landmarker.task"
L_EAR, R_EAR, L_SH, R_SH, L_EL, R_EL = 7, 8, 11, 12, 13, 14
FACE_VFOV = 63.0      # vertical field of view MediaPipe's face geometry assumes
CAM_VFOV = 43.0       # typical webcam; change camera_vfov in config if you know yours

# Smallest change from the start of the work block that counts. Above the measuring noise, but our own judgement.
THRESH = {"raised_cm": 1.5, "closer_pct": 12.0, "down_deg": 10.0, "sh_deg": 3.0, "tilt_deg": 5.0}
TURNED_DEG = 25.0     # head turned further than this: side comparisons are skipped for that frame

# Values kept per minute. Right and left are your own right and left.
KEYS = ("sh", "gr", "gl", "dist", "roll", "pitch", "hy", "er", "el")


def measure(M, lm, w, h, cam_vfov=CAM_VFOV):
    """Posture numbers from one frame.

    M: 4x4 face matrix (cm, y up, z toward the viewer). lm: pose landmarks (0-1).
      sh     shoulder line in degrees, positive = right shoulder higher
      gr, gl height from the right / left shoulder up to the ears, cm (smaller = shoulder up or head sunk)
      dist   camera to face, cm (rough)
      er, el how far the right / left elbow is out to the side of the shoulder, cm
             (reaching for a mouse). None when the elbow is outside the picture
      roll   head tilt in degrees, positive = toward the right shoulder
      pitch  head nod in degrees, positive = looking down
      yaw    head turn in degrees, positive = toward the left
      hy, cx head height and sideways position in the picture, cm
    """
    for i in (L_SH, R_SH):
        p = lm[i]
        if (getattr(p, "visibility", 1.0) or 0.0) < 0.5 or not (0 <= p.x <= 1 and p.y <= 1):
            return None
    depth = -float(M[2][3])
    if depth <= 0:
        return None
    px_cm = (h / 2) / math.tan(math.radians(FACE_VFOV / 2)) / depth      # pixels per cm at the face
    ear_x = (lm[L_EAR].x + lm[R_EAR].x) / 2 * w
    ear_y = (lm[L_EAR].y + lm[R_EAR].y) / 2 * h
    lx, ly, rx, ry = lm[L_SH].x * w, lm[L_SH].y * h, lm[R_SH].x * w, lm[R_SH].y * h
    if lx - rx < 20:      # facing the camera, your left is on the picture's right
        return None
    def elbow(i, shoulder_x, outward):
        p = lm[i]
        if (getattr(p, "visibility", 1.0) or 0.0) < 0.5 or not (0 <= p.x <= 1 and p.y <= 1):
            return None
        return (p.x * w - shoulder_x) * outward / px_cm
    yaw = math.degrees(math.asin(max(-1.0, min(1.0, -float(M[2][0]) / math.hypot(M[0][0], M[1][0], M[2][0])))))
    return {
        "sh": math.degrees(math.atan2(ly - ry, lx - rx)),
        "gr": (ry - ear_y) / px_cm,
        "gl": (ly - ear_y) / px_cm,
        "dist": depth * math.tan(math.radians(FACE_VFOV / 2)) / math.tan(math.radians(cam_vfov / 2)),
        "roll": math.degrees(math.atan2(M[1][0], M[0][0])),
        "pitch": math.degrees(math.atan2(M[2][1], M[2][2])),
        "yaw": yaw,
        "hy": (h / 2 - ear_y) / px_cm,
        "cx": (ear_x - w / 2) / px_cm,
        "er": elbow(R_EL, rx, -1),
        "el": elbow(L_EL, lx, 1),
    }


def moved(f, prev):
    """True if head or body shifted noticeably since the previous sample."""
    if not f or not prev:
        return True
    return (math.hypot(f["cx"] - prev["cx"], f["hy"] - prev["hy"]) > 2.5
            or abs(f["dist"] / prev["dist"] - 1) > 0.05
            or abs(f["roll"] - prev["roll"]) > 4
            or abs(f["pitch"] - prev["pitch"]) > 6
            or abs(f["yaw"] - prev["yaw"]) > 10)


def medians(samples, keys=KEYS, nd=None):
    """Middle value per key. None when most samples lack it."""
    out = {}
    for k in keys:
        v = [s[k] for s in samples if s.get(k) is not None]
        m = statistics.median(v) if v and 2 * len(v) >= len(samples) else None
        out[k] = m if m is None or nd is None else round(m, nd)
    return out


def raised_side(d, limit):
    """Which shoulder came up: 'right', 'left', 'both' or None. d holds changes from the start.

    The ear-to-shoulder gap also shrinks when the head sinks, so the shoulder
    itself has to be higher in the picture for at least half of the change.
    """
    up = {s: d[g] <= -limit and d["hy"] - d[g] >= limit / 2 for s, g in (("right", "gr"), ("left", "gl"))}
    return "both" if all(up.values()) else "right" if up["right"] else "left" if up["left"] else None


def classify(f, start, th=THRESH):
    """Flags for one frame compared with the start of the work block."""
    if not f:
        return {"ok": False}
    s = {"ok": True, "tilt": round(f["roll"], 1)}
    if abs(f["yaw"]) > TURNED_DEG:
        s["turned"] = "left" if f["yaw"] > 0 else "right"
        return s
    if abs(f["sh"]) >= th["sh_deg"]:            # plain alignment, whatever the start looked like
        s["lvl"] = "right" if f["sh"] > 0 else "left"
    if not start:
        return s
    d = {k: f[k] - start[k] for k in ("sh", "gr", "gl", "roll", "pitch", "hy")}
    s.update(
        raised=raised_side(d, th["raised_cm"]) or False,
        forward=f["dist"] <= start["dist"] * (1 - th["closer_pct"] / 100),
        down=d["pitch"] >= th["down_deg"],
        right_high=d["sh"] >= th["sh_deg"],
        left_high=d["sh"] <= -th["sh_deg"],
        tilted=abs(d["roll"]) >= th["tilt_deg"],
    )
    return s


class BlockStart:
    """The start of the current work block, found automatically."""
    SETTLE, UNTIL, GAP = 60, 360, 180      # seconds

    def __init__(self):
        self.t0 = self.last = self.pos = self.ref = None
        self.buf = []

    def add(self, ts, f, pos):
        """Feed one frame. Returns the start values once the first 6 minutes are in."""
        if self.last is None or ts - self.last > self.GAP or pos != self.pos:
            self.t0, self.pos, self.buf, self.ref = ts, pos, [], None
        self.last = ts
        age = ts - self.t0
        if f and abs(f["yaw"]) <= TURNED_DEG and self.SETTLE <= age < self.UNTIL:
            self.buf.append(f)
        if self.ref is None and age >= self.UNTIL and len(self.buf) >= 5:
            self.ref = medians(self.buf)
        return self.ref


class DeskHeight:
    """Notices when you switch between sitting and standing.

    - The screen rises with the desk: the room behind you slides down in the picture.
    - The screen stays put: your head rises in the picture.
    Only the direction is used, so nothing has to be taught. The first position of the day is assumed to
    be sitting until the first switch. A plain wall behind you gives nothing to follow.
    Works on a tiny grey copy of the picture kept in memory.
    """
    W, H, MAX, MIN = 160, 90, 45, 6      # picture size and the smallest / largest slide, in its pixels

    def __init__(self):
        self.ref = self.ref_hy = self.pending = None

    @staticmethod
    def slide(a, b, cols):
        """(rows that b's scene lies below a's, how well it fits, how well no movement fits)."""
        import numpy as np
        a, b = a[:, cols], b[:, cols]
        def fit(s):
            x, y = (a[:a.shape[0] - s], b[s:]) if s >= 0 else (a[-s:], b[:s])
            x, y = x - x.mean(), y - y.mean()
            d = math.sqrt(float((x * x).sum() * (y * y).sum()))
            return float((x * y).sum()) / d if d > 0 else 0.0
        best = max(range(-DeskHeight.MAX, DeskHeight.MAX + 1), key=fit)
        return best, fit(best), fit(0)

    def update(self, frame, span, f):
        """Feed one picture. Returns 'stand' or 'sit' when a switch is clear in two pictures in a row, else None."""
        import cv2, numpy as np
        g = cv2.GaussianBlur(cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (self.W, self.H), interpolation=cv2.INTER_AREA), (0, 0), 1).astype("float32")
        free = np.ones(self.W, bool)
        if span:                                     # leave out the columns with the person in them
            free[max(0, int(span[0] * self.W)):max(0, int(span[1] * self.W) + 1)] = False
        hy = f["hy"] if f else None
        if self.ref is None:
            self.ref, self.ref_hy = (g, free), hy
            return None
        cols = free & self.ref[1]
        up = None
        if cols.sum() >= self.W // 5 and g[:, cols].std() > 8:
            s, fit, still = self.slide(self.ref[0], g, cols)
            if abs(s) >= self.MIN and fit > 0.6 and fit - still > 0.15:
                up = s > 0
            elif still > 0.6 and hy is not None and self.ref_hy is not None and abs(hy - self.ref_hy) > 20:
                up = hy > self.ref_hy                # same room, but the head is far higher or lower
        if up is not None:
            if self.pending == up:
                self.ref, self.ref_hy, self.pending = (g, free), hy, None
                return "stand" if up else "sit"
            self.pending = up
            return None
        self.pending = None
        self.ref, self.ref_hy = (g, free), hy if hy is not None else self.ref_hy     # follow the daylight
        return None


class Camera:
    def __init__(self, cfg, home):
        self.cfg = cfg
        self.home = home
        self.cap = None
        self.pose = None
        self.face = None
        self.face_seen = False       # from the latest picture
        self.person = None           # the person's left and right edge in it, 0-1
        self.stop = threading.Event()

    def _model(self, url):
        path = os.path.join(self.home, url.rsplit("/", 1)[-1])
        if not os.path.exists(path):
            urllib.request.urlretrieve(url, path + ".part")     # a broken download never looks finished
            os.replace(path + ".part", path)
        return path

    def _load(self):
        import cv2
        from mediapipe.tasks.python import vision, BaseOptions
        if self.pose is None:
            self.pose = vision.PoseLandmarker.create_from_options(
                vision.PoseLandmarkerOptions(base_options=BaseOptions(model_asset_path=self._model(POSE_URL))))
        if self.face is None:
            self.face = vision.FaceLandmarker.create_from_options(
                vision.FaceLandmarkerOptions(base_options=BaseOptions(model_asset_path=self._model(FACE_URL)),
                                             output_facial_transformation_matrixes=True))
        if self.cap is None:
            self.cap = cv2.VideoCapture(self.cfg.get("camera_index", 0))
            self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
            self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)

    def release(self):
        if self.cap is not None:
            self.cap.release()
            self.cap = None

    def analyse(self, frame):
        """Measurements from one BGR picture, or None if face or shoulders aren't visible."""
        import cv2, mediapipe as mp
        self.person, self.face_seen = None, False
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        h, w = rgb.shape[:2]
        pose = self.pose.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb))
        if not pose.pose_landmarks:
            return None
        lm = pose.pose_landmarks[0]
        a, b = sorted((lm[L_SH].x, lm[R_SH].x))
        self.person = (a - 0.4 * (b - a), b + 0.4 * (b - a))
        # The face model misses faces that are small in the picture, so give it a square around the head.
        side = int(1.6 * math.dist((lm[L_SH].x * w, lm[L_SH].y * h), (lm[R_SH].x * w, lm[R_SH].y * h)))
        if side < 60:
            return None
        x0 = int((lm[L_EAR].x + lm[R_EAR].x) / 2 * w) - side // 2
        y0 = int((lm[L_EAR].y + lm[R_EAR].y) / 2 * h) - side // 2
        l, t, r, d = max(0, -x0), max(0, -y0), max(0, x0 + side - w), max(0, y0 + side - h)
        head = rgb[max(0, y0):y0 + side, max(0, x0):x0 + side]
        if not head.size:
            return None
        head = cv2.resize(cv2.copyMakeBorder(head, t, d, l, r, cv2.BORDER_REPLICATE), (512, 512))
        face = self.face.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=head))
        self.face_seen = bool(face.facial_transformation_matrixes)
        if not self.face_seen:
            return None
        M = face.facial_transformation_matrixes[0].copy()
        M[2][3] *= h / side                          # distance as if the whole picture had been used
        return measure(M, lm, w, h, self.cfg.get("camera_vfov") or CAM_VFOV)

    def read(self):
        """One frame -> (measurements or None, frame)."""
        self._load()
        ok, frame = self.cap.read()
        if not ok:
            return None, None
        return self.analyse(frame), frame

    def preview(self, seconds=20):
        """Show what the camera sees with live numbers, to check the view. Nothing is recorded."""
        import cv2
        title = "Neck Lab webcam check"
        seen = total = 0
        self._load()          # the first time this downloads the models (about 35 MB), so start the clock after it
        end = time.time() + seconds
        while time.time() < end:
            f, frame = self.read()
            if frame is None:
                break
            total += 1
            seen += bool(f)
            lines = [f"Checking the view, closes in {int(end - time.time()) + 1} s"]
            if f:
                lines += [f"Shoulder line {f['sh']:+.0f} deg (+ = right higher)",
                          f"Ear to shoulder: right {f['gr']:.0f} cm, left {f['gl']:.0f} cm",
                          f"Head tilt {f['roll']:+.0f} deg (+ = to the right)",
                          f"Distance about {f['dist']:.0f} cm"]
            else:
                lines += ["Can't see your face and both shoulders: tilt the camera or add light"]
            for i, t in enumerate(lines):
                for color, thick in (((0, 0, 0), 4), ((0, 220, 255), 1)):
                    cv2.putText(frame, t, (14, 34 + 30 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, thick)
            cv2.imshow(title, frame)
            if cv2.waitKey(1) == 27:
                break
        cv2.destroyAllWindows()
        return seen / total if total else None

    def burst(self, frames=5):
        """A short look: a few frames over about 3 seconds, then the camera is free for other programs.

        Returns (median measurements or None, someone's face was seen, last frame, person's x-range or None),
        or None when the camera gave no picture, for example because a video call is using it.
        """
        self._load()
        try:
            for _ in range(10):                      # let exposure settle
                self.cap.read()
            good, seen, last, span = [], 0, None, None
            for i in range(frames):
                if i:
                    self.stop.wait(0.6)
                ok, frame = self.cap.read()
                if not ok:
                    continue
                last = frame
                f = self.analyse(frame)
                seen += self.face_seen
                span = self.person or span
                if f:
                    good.append(f)
        finally:
            self.release()
        if last is None:
            return None
        f = medians(good, KEYS + ("yaw", "cx")) if len(good) >= 2 else None
        return f, seen >= 2, last, span

    def loop(self, tracker, wanted):
        """Look once a minute while you're at the computer. `wanted()` is False when you're away."""
        th = dict(THRESH, **{k: v for k, v in (self.cfg.get("thresholds") or {}).items() if k in THRESH})
        prev = None
        block, desk = BlockStart(), DeskHeight()
        while not self.stop.is_set():
            started = time.time()
            if self.cfg.get("camera_enabled") and wanted():
                try:
                    r = self.burst()
                    ts = time.time()
                    if r:
                        f, seen, frame, span = r
                        if seen:
                            tracker.seen(ts)
                            pos = desk.update(frame, span, f)
                            if pos:
                                tracker.camera_position(pos)
                        s = classify(f, block.add(ts, f, tracker.position), th)
                        if f:
                            s["moved"] = moved(f, prev)
                            prev = f
                        s["ts"] = ts
                        tracker.posture_sample(s, f)
                except Exception as e:
                    print("camera:", e)
                    self.release()
                    self.stop.wait(30)
            self.stop.wait(max(5, self.cfg.get("camera_every_s", 60) - (time.time() - started)))
