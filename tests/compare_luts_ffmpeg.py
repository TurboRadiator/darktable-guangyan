"""Cross-check every new .cube with FFmpeg using a synthetic RGB48LE patch."""

from pathlib import Path
import tempfile
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
if sys.platform not in ("win32", "darwin"):
    sys.path.insert(1, str(ROOT / "lib"))

import numpy as np
import profiles


def verify(tmp):
    rng = np.random.default_rng(42)
    rgb = rng.integers(0, 65536, (128, 128, 3), dtype="<u2")
    errors = []
    for key in profiles.NEW_KEYS:
        settings = {"profile": key}
        profiles.export(tmp / "style.cube", settings)
        result = subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgb48le",
                "-s",
                "128x128",
                "-i",
                "pipe:0",
                "-vf",
                "lut3d=file=style.cube:interp=trilinear",
                "-pix_fmt",
                "rgb48le",
                "-frames:v",
                "1",
                "-f",
                "rawvideo",
                "pipe:1",
            ],
            input=rgb.tobytes(),
            cwd=tmp,
            capture_output=True,
            check=True,
        )
        other = np.frombuffer(result.stdout, dtype="<u2").reshape(rgb.shape)
        err = np.abs(other.astype("i4") - profiles.apply(rgb, settings))
        assert err.max() <= 1, (key, err.max())
        errors.append(err)
    print(
        f"{len(errors)} LUTs / {rgb.size * len(errors)} channel values. Maximum absolute error {np.max(errors)} of 65535, mean {np.mean(errors):.6f}."
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=sys.argv[1] if len(sys.argv) > 1 else None) as temp:
        verify(Path(temp).resolve())
