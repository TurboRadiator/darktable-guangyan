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


class Detector:
    def __init__(self):
        import mediapipe as mp

        self.mp = mp
        V = mp.tasks.vision

        def model(name):
            return mp.tasks.BaseOptions(model_asset_path=str(MODEL / name))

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

        rgb = to8(scaled(rgb, 1800))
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

        def scan(x, y, ww, hh):
            if min(ww, hh) < 56:
                return
            crop = rgb[y : y + hh, x : x + ww]
            for lm in self.fm.detect(self.image(crop)).face_landmarks:
                a = np.array([(p.x * ww + x, p.y * hh + y) for p in lm], np.float32)
                if not np.isfinite(a).all() or len(a) < 478:
                    continue
                span = np.linalg.norm(a[10] - a[152])
                if span < 24 or np.linalg.norm(a[33] - a[263]) < 8:
                    continue
                if any(np.linalg.norm(a[1] - b[1]) < 0.38 * span for b in faces):
                    continue
                faces.append(a)

        scan(0, 0, w, h)
        # Re-detect small faces near a pose before falling back to overlapping tiles.
        for pose in poses:
            nose = pose[0, :2] * [w, h]
            if pose[0, 2] < 0.55 or any(
                np.linalg.norm(f[1] - nose) < 0.48 * np.linalg.norm(f[10] - f[152]) for f in faces
            ):
                continue
            r = int(
                np.clip(
                    np.linalg.norm((pose[7, :2] - pose[8, :2]) * [w, h]) * 2.4, 72, min(w, h) * 0.47
                )
            )
            x, y = np.clip(np.rint(nose).astype(int) - r, 0, np.maximum([w - 2 * r, h - 2 * r], 0))
            scan(x, y, min(2 * r, w), min(2 * r, h))
        if not faces and min(w, h) > 340 and (poses or (parts == 3).sum() > 80):
            d = int(min(w, h) * 0.60)
            for y in np.linspace(0, h - d, 3, dtype=int):
                for x in np.linspace(0, w - d, 3, dtype=int):
                    scan(x, y, d, d)
        faces.sort(key=lambda f: f[1, 0])
        return Analysis([f / np.float32([w, h]) for f in faces], poses, parts)


class Analysis:
    def __init__(self, faces, poses, parts):
        self.faces, self.poses, self.parts = faces, poses, parts

    def for_image(self, rgb, target=0):
        h, w = rgb.shape[:2]
        fs = [f * np.float32([w, h]) for f in self.faces]
        ps = [a * np.float32([w, h, 1, 1]) for a in self.poses]
        # 0 = all, -1 = largest face, 1..n = left to right.
        if target and fs:
            fs = (
                [max(fs, key=lambda f: np.linalg.norm(f[10] - f[152]))]
                if target == -1
                else fs[target - 1 : target]
            )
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
        elif target and not fs:
            ps = []
        return fs, ps, cv.resize(self.parts, (w, h), interpolation=cv.INTER_NEAREST)
