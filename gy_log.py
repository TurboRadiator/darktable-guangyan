"""Small offline support records. Never serialize exception text or user paths."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
from importlib.metadata import version, PackageNotFoundError
from pathlib import Path
import json
import os
import platform
import re
import sys
import time
import traceback
import uuid

VERSION = "0.5.12"
ENABLED = False
LIMIT = 512 * 1024
BASE = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "darktable"
RUN = uuid.uuid4().hex[:12]
ALLOWED = {
    "stage",
    "status",
    "mode",
    "format",
    "depth",
    "count",
    "ms",
    "faces",
    "poses",
    "code",
    "os",
    "arch",
    "python",
    "numpy",
    "cv2",
    "mediapipe",
    "pillow",
    "gtk",
    "errno",
    "winerror",
    "reason",
    "lut",
    "metadata",
    "display",
    "dt",
    "api",
}
TOKEN = re.compile(r"[a-zA-Z0-9._+-]{1,48}")
REASONS = (
    ("ExifTool", "exiftool"),
    ("ICC", "icc"),
    ("元数据", "metadata"),
    ("位深", "depth"),
    ("16 位", "depth"),
    ("8 位", "depth"),
    ("MediaPipe", "model"),
    ("模型", "model"),
    ("UTF-8", "locale"),
    ("色表", "lut"),
    ("cube", "lut"),
    ("Gtk", "gtk"),
)


def setup(config, run=None):
    global BASE, RUN, ENABLED
    ENABLED = True
    BASE = Path(config)
    if run and re.fullmatch(r"[a-f0-9-]{8,50}", run):
        RUN = run


def logfile():
    return BASE / "guangyan.log"


def _safe(v):
    return type(v) in (int, bool) or isinstance(v, str) and TOKEN.fullmatch(v)


def _error(exc):
    kind = type(exc).__name__
    data = {"exception": kind if _safe(kind) else "Exception"}
    reason = next((name for token, name in REASONS if token in str(exc)), None)
    if reason:
        data["reason"] = reason
    for code in ("errno", "winerror", "returncode"):
        v = getattr(exc, code, None)
        if isinstance(v, int):
            data[code] = v
    # Code positions only, no source lines, file paths or frame variables.
    root = Path(__file__).resolve().parent
    frames = []
    for frame, lineno in traceback.walk_tb(exc.__traceback__):
        file = Path(frame.f_code.co_filename)
        if file.parent in (root, root / "native") and _safe(file.name):
            frames.append(f"{file.name}:{lineno}")
    if frames:
        data["where"] = ">".join(frames[-6:])
    return data


def event(stage, status="ok", exc=None, **fields):
    """Logging failure must never interrupt a render or replace the real error."""
    if not ENABLED:
        return False
    try:
        log = logfile()
        if log.is_symlink():
            return False
        log.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if log.exists() and log.stat().st_size >= LIMIT:
            os.replace(log, log.with_suffix(".log.1"))
        row = dict(
            time=datetime.now(timezone.utc).isoformat(timespec="milliseconds"), run=RUN, app=VERSION
        )
        row.update(
            {
                k: v
                for k, v in dict(fields, stage=stage, status=status).items()
                if k in ALLOWED and _safe(v)
            }
        )
        if exc is not None:
            row.update(_error(exc))
        content = (json.dumps(row, ensure_ascii=True, separators=(",", ":")) + "\n").encode()
        flags = (
            os.O_WRONLY
            | os.O_APPEND
            | os.O_CREAT
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_BINARY", 0)
        )
        with os.fdopen(os.open(log, flags, 0o600), "ab") as out:
            out.write(content)
        return True
    except Exception:
        return False


@contextmanager
def stage(name, **info):
    start = time.monotonic()
    event(name, "begin", **info)
    try:
        yield
    except Exception as exc:
        event(name, "failed", exc=exc, ms=round(1000 * (time.monotonic() - start)), **info)
        raise
    else:
        event(name, ms=round(1000 * (time.monotonic() - start)), **info)


def environment():
    fields = dict(os=sys.platform, arch=platform.machine(), python=platform.python_version())
    for name, pkg in (
        ("numpy", "numpy"),
        (
            "cv2",
            "opencv-contrib-python"
            if sys.platform in ("win32", "darwin")
            else "opencv-python-headless",
        ),
        ("mediapipe", "mediapipe"),
        ("pillow", "Pillow"),
        ("gtk", "PyGObject"),
    ):
        try:
            v = version(pkg)
        except (PackageNotFoundError, ValueError, OSError):
            v = getattr(sys.modules.get(name), "__version__", "unknown")
        if _safe(v):
            fields[name] = v
    return fields


def report():
    """Export bounded, validated diagnostic fields only, including launcher failures."""
    data = [f"Guangyan {VERSION}  UTC", json.dumps(environment(), sort_keys=True)]
    lines = []
    for path in (logfile(), BASE / "guangyan-launch.log"):
        if not path.is_file() or path.is_symlink():
            continue
        try:
            with path.open("rb") as f:
                f.seek(max(0, path.stat().st_size - LIMIT))
                entries = f.read(LIMIT).decode("utf-8", "replace").splitlines()[-180:]
        except OSError:
            continue
        for line in entries:
            if len(line) > 2048:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if not isinstance(row, dict):
                continue
            stamp = row.get("time", "")
            if not isinstance(stamp, str) or not re.fullmatch(r"[0-9T+Z:.-]{16,35}", stamp):
                continue
            fields = [
                f"{k}={v}"
                for k, v in row.items()
                if k in (ALLOWED | {"app", "run", "exception", "returncode"}) and _safe(v)
            ]
            where = row.get("where", "")
            if isinstance(where, str) and re.fullmatch(
                r"(?:[a-zA-Z0-9_]+\.py:[0-9]+>?){1,6}", where
            ):
                fields.append(where)
            lines.append(stamp + "  " + " ".join(fields))
    return "\n".join(data + sorted(lines)[-180:]) + "\n"
