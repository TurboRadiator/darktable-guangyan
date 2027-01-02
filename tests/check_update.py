"""Offline update checks with real runtime files and a disposable installation."""

import io
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import threading
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import gy_update as update


def runtime():
    files = {}
    for folder in (ROOT, ROOT / "native", ROOT / "color_data"):
        for path in folder.iterdir():
            name = path.relative_to(ROOT).as_posix()
            if update.RUNTIME.fullmatch(name):
                files[name] = path.read_bytes()
    if (ROOT / "release.json").is_file():
        release = update.parse((ROOT / "release.json").read_bytes())
        assert release["version"] == update.gy_log.VERSION
        assert release["sha256"] == update.fingerprint(files), "Refresh release.json"
    return files


def package(source, version):
    files = source.copy()
    files["gy_log.py"] = re.sub(
        rb'^VERSION = "[0-9.]+"', f'VERSION = "{version}"'.encode(), files["gy_log.py"], flags=re.M
    )
    release = {"version": version, "notes": "测试更新", "sha256": update.fingerprint(files)}
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as z:
        for name, data in files.items():
            z.writestr(update.PREFIX + name, data)
        # Non-runtime names must never be extracted, even inside the archive root.
        for name in ("../../../escape.py", r"..\escape.py", "local_profiles/private.cube", "lib/a.py"):
            z.writestr(update.PREFIX + name, b"unwanted")
    return release, archive.getvalue()


def launch(base, config, release, data=None, consent=False, expected=(), failed=False):
    urls = []

    def fetch(url, limit, timeout):
        urls.append(url)
        if url == update.MANIFEST:
            if release is None:
                raise TimeoutError("offline")
            return json.dumps(release).encode()
        assert url == update.ARCHIVE and consent
        return data

    with patch.object(update, "download", fetch), patch.object(update, "prompts") as prompts:
        ui = prompts.return_value
        ui.confirm.return_value = consent
        ui.install.side_effect = lambda action: action()
        result = update.choose(base, config)
        assert tuple(urls) == expected, urls
        if data is not None:
            ui.confirm.assert_called_once()
            assert ui.confirm.call_args.args[1:] == (release["version"], release["notes"])
        else:
            prompts.assert_not_called()
        assert ui.install.call_count == int(consent)
        assert ui.failed.call_count == int(failed)
        return result


def check(folder):
    base = folder / "光颜 München"
    config = folder / "config"
    config.mkdir()
    files = runtime()
    original = {
        "local_profiles/private.cube": b"private",
        "models/model": b"model",
        "lib/module.py": b"library",
        "main.py": b"local edits",
        **{name: files[name] for name in (
            "sources.json", "native/requirements.txt", "native/environment.yml"
        )},
    }
    for name, data in original.items():
        path = base / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    local = update.gy_log.VERSION
    major, minor, patch_number = update.number(local)
    version = f"{major}.{minor}.{patch_number + 1}"
    second = f"{major}.{minor}.{patch_number + 2}"
    assert update.number("0.5.10") > update.number("0.5.9")
    release, good = package(files, version)
    check_only = (update.MANIFEST,)
    both = check_only + (update.ARCHIVE,)
    slots = base / update.SLOTS

    for other in (local, "0.0.0", "bad", "../path"):
        assert launch(base, config, dict(release, version=other), expected=check_only) is None
    disabled = config / "guangyan-no-update"
    disabled.touch()
    assert launch(base, config, release) is None
    disabled.unlink()
    assert launch(base, config, release, good, False, check_only) is None
    assert not slots.exists()

    assert launch(base, config, release, good, True, both) == release
    active = slots / release["sha256"]
    assert not (base / "escape.py").exists() and not (active / "lib").exists()
    assert not (active / "local_profiles").exists()
    assert update.active(base) == release
    for remote in (None, release, dict(release, version=local)):
        assert launch(base, config, remote, expected=check_only) == release

    newer, archive = package(files, second)
    changed, incompatible = package(dict(files, **{"sources.json": b"{}"}), second)
    for candidate, data in (
        (newer, b"broken zip"),
        (dict(newer, sha256="0" * 64), archive),
        (dict(release, version=second), good),
        (changed, incompatible),
    ):
        assert launch(base, config, candidate, data, True, both, True) == release
        assert update.active(base) == release

    # A previous installation or a local modification must not be overwritten.
    target = slots / newer["sha256"]
    target.mkdir()
    (target / "main.py").write_bytes(b"edited")
    assert launch(base, config, newer, archive, True, both, True) == release
    assert (target / "main.py").read_bytes() == b"edited"
    (active / "main.py").write_bytes(b"corrupt")
    assert update.active(base) is None
    (slots / "current").write_text("../escape", encoding="ascii")
    assert update.active(base) is None
    for name, data in original.items():
        assert (base / name).read_bytes() == data


def timeout():
    release = threading.Event()

    def stalled(*args):
        release.wait(5)
        return b'{}'

    with patch.object(update, "download", stalled), patch.object(update.gy_log, "event") as event:
        try:
            assert update.latest(timeout=0.05) is None
            event.assert_any_call("update", "timeout")
        finally:
            release.set()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=sys.argv[1] if len(sys.argv) > 1 else None) as tmp:
        with patch.dict(os.environ, GUANGYAN_NO_UPDATE="0"):
            check(Path(tmp))
            timeout()
    print("Update consent, offline use, timeout, rollback and preservation of local files passed.")
