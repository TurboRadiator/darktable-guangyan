"""Hosted checks use a disposable config, public models and synthetic images."""

from pathlib import Path
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[1]


def run(*args):
    print("::group::" + " ".join(args), flush=True)
    result = subprocess.run(
        [sys.executable, "-I", "-B", "-X", "utf8", *args],
        cwd=root,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    )
    print(result.stdout, result.stderr, flush=True)
    print("::endgroup::", flush=True)
    if result.returncode:
        # Keep the actionable exception in the check summary on both platforms.
        msg = (
            (result.stderr or result.stdout)[-1400:]
            .replace("%", "%25")
            .replace("\n", "%0A")
            .replace("\r", "%0D")
        )
        print("::error::" + msg, flush=True)
        sys.exit(1)


with tempfile.TemporaryDirectory() as temp:
    args = ["install.py", "--native", "--config", str(Path(temp) / "config")]
    run("native/test_native.py")
    run(*args)
    run(*args, "--verify")
    run("tests/check_platform.py", temp)
    run("tests/check_update.py", temp)
    run("tests/check_calibration.py")
    run("tests/check_contour.py", "--synthetic")
    run("native/ui_smoke.py")
    run(*args, "--uninstall")
