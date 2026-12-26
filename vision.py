"""One local MediaPipe session per worker. No network or image telemetry."""

from pathlib import Path
import cv2 as cv
import numpy as np

MODEL = Path(__file__).resolve().parent / "models"


def scaled(rgb, side):
    h, w = rgb.shape[:2]
    s = min(1.0, side / max(h, w))
    return (
        cv.resize(rgb, (max(1, round(w * s)), max(1, round(h * s))), interpolation=cv.INTER_AREA)
        if s < 1
        else rgb
    )


def _analysis_light(rgb):
    """Lift deep shadows for inference, leaving the full-depth source alone."""
    gray = cv.cvtColor(scaled(rgb, 240), cv.COLOR_RGB2GRAY)
    white = np.percentile(gray, 93)
    if white >= 57:
        return rgb
    gain = min(32.0, 150.0 / max(white, 1))
    codes = np.arange(256, dtype=np.float32)
    table = np.rint(codes * gain / (1 + codes * ((gain - 1) / 255)))
    return cv.LUT(rgb, table.astype(np.uint8))


def _square(center, side, w, h):
    side = min(int(side), w, h)
    x, y = np.clip(np.rint(center).astype(int) - side // 2, 0, [w - side, h - side])
    return x, y, side, side


def _span(face):
    return float(np.linalg.norm(face[10] - face[152]))


def _tiles(w, h):
    """A bounded second scale for distant people, including in group shots."""
    if min(w, h) < 210 or max(w, h) < 420:
        return
    side = min(w, h, max(260, int(0.16 * max(w, h))))

    def starts(length):
        return np.linspace(
            0, length - side, 1 + min(9, int(np.ceil((length - side) / (0.66 * side)))), dtype=int
        )

    for y in starts(h):
        for x in starts(w):
            yield x, y, side, side


class Detector:
    def __init__(self):
        import mediapipe as mp

        self.mp = mp
        V = mp.tasks.vision

        def model(name):
            # Native file APIs can fail for non-ASCII Windows paths. Have
            # Python open the asset and pass its bytes to the Tasks runtime.
            return mp.tasks.BaseOptions(model_asset_buffer=(MODEL / name).read_bytes())

        self.fm = V.FaceLandmarker.create_from_options(
            V.FaceLandmarkerOptions(
                base_options=model("face_landmarker.task"),
                num_faces=10,
                min_face_detection_confidence=0.44,
                min_face_presence_confidence=0.5,
            )
        )
        self.pm = V.PoseLandmarker.create_from_options(
            V.PoseLandmarkerOptions(
                base_options=model("pose_landmarker_lite.task"),
                num_poses=6,
                min_pose_detection_confidence=0.44,
                min_pose_presence_confidence=0.5,
            )
        )
        self.seg = V.ImageSegmenter.create_from_options(
            V.ImageSegmenterOptions(
                base_options=model("selfie_multiclass_256x256.tflite"),
                output_category_mask=True,
                output_confidence_masks=False,
            )
        )

    def close(self):
        for model in [self.seg, self.fm, self.pm]:
            model.close()

    def image(self, rgb):
        return self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))

    def analyze(self, rgb):
        # Only the small ML input needs SRGB8. Render samples stay native.
        from rgbio import to8

        rgb = _analysis_light(to8(scaled(rgb, 1800)))
        h, w = rgb.shape[:2]
        frame = self.image(rgb)
        parts = self.seg.segment(self.image(scaled(rgb, 850))).category_mask.numpy_view().copy()
        if parts.ndim == 3:
            parts = parts[..., 0]
        poses = []
        for landmarks in self.pm.detect(frame).pose_landmarks:
            a = np.array(
                [[p.x, p.y, p.visibility or 0, p.presence or 0] for p in landmarks], np.float32
            )
            if np.isfinite(a).all() and (a[11:13, 2:].min(axis=1) > 0.38).all():
                poses.append(a)
        faces = []

        def candidates(x, y, ww, hh):
            if min(ww, hh) < 56 or len(faces) >= 10:
                return
            crop = rgb[y : y + hh, x : x + ww]
            # Backlit portraits often look bright in the full frame, but a
            # tile or a pose-centred crop can be entirely in shadow.
            if ww < w or hh < h:
                crop = _analysis_light(crop)
            for lm in self.fm.detect(self.image(crop)).face_landmarks:
                if len(faces) >= 10:
                    break
                a = np.array([(p.x * ww + x, p.y * hh + y) for p in lm], np.float32)
                if len(a) < 478 or not np.isfinite(a).all():
                    continue
                span = _span(a)
                if span < 24 or np.linalg.norm(a[33] - a[263]) < 8:
                    continue
                if any(np.linalg.norm(a[1] - b[1]) < 0.39 * max(span, _span(b)) for b in faces):
                    continue
                yield a

        faces.extend(candidates(0, 0, w, h))
        for pose in poses:
            nose = pose[0, :2] * [w, h]
            if pose[0, 2] < 0.55 or any(
                np.linalg.norm(f[1] - nose) < 0.48 * _span(f) for f in faces
            ):
                continue
            ears = np.linalg.norm((pose[7, :2] - pose[8, :2]) * [w, h])
            faces.extend(candidates(*_square(nose, max(144, ears * 4.8), w, h)))

        # The global segmenter and pose model can both miss a distant face.
        # Search small overlapping squares even if a larger face was found.
        # Require a second consistent, centred mesh to reject tile fragments.
        for x, y, side, _ in _tiles(w, h):
            if len(faces) >= 10:
                break
            center = np.float32([x + side / 2, y + side / 2])
            if any(np.linalg.norm(f[1] - center) < 0.47 * _span(f) for f in faces):
                continue
            patch = rgb[y : y + side : 4, x : x + side : 4]
            if np.ptp(patch[..., 1]) < 4:
                continue
            for probe in candidates(x, y, side, side):
                span = _span(probe)
                if span > 0.90 * side:
                    continue
                for f in candidates(*_square(probe[1], max(96, 2.45 * span), w, h)):
                    if (
                        np.linalg.norm(probe[1] - f[1]) < 0.23 * span
                        and 0.72 * span < _span(f) < 1.33 * span
                    ):
                        faces.append(f)
                        break
        for f in faces:
            self._recover_face(rgb, f, parts)
        faces.sort(key=lambda f: f[1, 0])
        return Analysis([f / np.float32([w, h]) for f in faces], poses, parts, (w, h))

    def _recover_face(self, rgb, face, parts):
        """Re-segment missing facial skin on a head crop, only inside the mesh."""
        h, w = rgb.shape[:2]
        sy, sx = parts.shape[0] / h, parts.shape[1] / w
        x, y, a, b = _square((face[10] + face[152]) / 2, max(122, _span(face) * 2.3), w, h)
        x0, y0, x1, y1 = round(sx * x), round(sy * y), round(sx * (x + a)), round(sy * (y + b))
        old = parts[y0:y1, x0:x1]
        local = np.rint(face * [sx, sy] - [x0, y0]).astype(np.int32)
        hull = np.zeros_like(old)
        cv.fillConvexPoly(hull, cv.convexHull(local), 1)
        core = hull.astype(bool)
        if not core.any():
            return
        score = np.mean(old[core] == 3)
        if score >= 0.88:
            return
        crop = _analysis_light(rgb[y : y + b, x : x + a])
        new = self.seg.segment(self.image(scaled(crop, 512))).category_mask.numpy_view().copy()
        new = cv.resize(new, old.shape[1::-1], interpolation=cv.INTER_NEAREST)
        if np.mean(new[core] == 3) > score + 0.07:
            old[core & (new == 3)] = 3


class Analysis:
    def __init__(self, faces, poses, parts, size=None):
        self.faces, self.poses, self.parts = faces, poses, parts
        # Pick once, so preview rounding cannot change which person is largest.
        self.size = np.float32(parts.shape[1::-1] if size is None else size)
        self.largest = max(
            range(len(faces)),
            key=lambda i: np.linalg.norm((faces[i][10] - faces[i][152]) * self.size),
            default=None,
        )

    def face_indices(self, target=0):
        """Stable zero-based indices for rendering and image-local corrections."""
        if not target:
            return range(len(self.faces))
        if target == -1:
            return () if self.largest is None else (self.largest,)
        return (target - 1,) if 1 <= target <= len(self.faces) else ()

    def for_image(self, rgb, target=0):
        h, w = rgb.shape[:2]
        fs = [self.faces[i] * np.float32([w, h]) for i in self.face_indices(target)]
        ps = [a * np.float32([w, h, 1, 1]) for a in self.poses]
        # 0 = all, -1 = largest face, 1..n = left to right.
        if target:
            if fs and ps:
                f = fs[0]
                a = min(ps, key=lambda p: np.linalg.norm(f[1] - p[0, :2]))
                ps = (
                    [a]
                    if np.linalg.norm(f[1] - a[0, :2]) < np.linalg.norm(f[10] - f[152]) * 0.80
                    else []
                )
            else:
                ps = []
        return fs, ps, cv.resize(self.parts, (w, h), interpolation=cv.INTER_NEAREST)
