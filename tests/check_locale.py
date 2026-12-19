"""Offline checks for locale negotiation and the worker/host path protocol."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
CLEAN = {k: v for k, v in os.environ.items() if not k.startswith(("LANG", "LC_"))}
CLEAN["OPENBLAS_NUM_THREADS"] = "1"


def check_selection():
    # Flatpak only installs selected language packs. Test the actual locales as
    # well as fallback on systems without the requested pack.
    installed = subprocess.check_output(["locale", "-a"], text=True).lower().splitlines()
    cases = [
        ({"LANG": "zh_CN"}, "zh_CN"),
        ({"LANG": "zh_CN.gbk"}, "zh_CN"),
        ({"LANG": "zh_TW.BIG5"}, "zh_TW"),
        ({"LANG": "en_US"}, "en_US"),
        ({"LANG": "en_GB.utf8"}, "en_GB"),
        ({"LANG": "C", "LANGUAGE": "zh"}, "zh_CN"),
        ({"LANG": "en_US", "LANGUAGE": "xx_YY:zh-HK:zh"}, "zh_HK"),
        ({"LANG": "zh_CN", "LC_ALL": "C.UTF-8", "LANGUAGE": "zh_CN:zh"}, "zh_CN"),
        ({"LANG": "en_US", "LC_CTYPE": "zh_CN.UTF-8"}, "zh_CN"),
        ({"LANG": "zh_CN", "LC_ALL": "en_US.utf8"}, "en_US"),
        ({"LANG": "xx_YY", "LANGUAGE": "xx_YY"}, "C"),
        ({}, "C"),
    ]
    code = """
import sys, locale, os
sys.path.insert(0, sys.argv[1])
from gy_locale import configure_locale
before = os.getenv('LANGUAGE')
name = configure_locale()
assert before == os.getenv('LANGUAGE')
assert name == os.environ['LC_ALL']
locale.setlocale(locale.LC_ALL, '')
assert locale.nl_langinfo(locale.CODESET).lower().replace('-', '') == 'utf8'
assert sys.getfilesystemencoding() == 'utf-8'
print(name)
"""
    count = 0
    for settings, region in cases:
        if region != "C" and region.lower() + ".utf8" not in installed:
            continue
        selected = subprocess.check_output(
            [sys.executable, "-I", "-B", "-X", "utf8", "-c", code, ROOT],
            env={**CLEAN, **settings}, text=True, timeout=10,
        ).strip()
        assert selected == region + ".UTF-8", (settings, selected)
        print(settings, "->", selected)
        count += 1
    print(f"Locale negotiation: {count} passed, {len(cases) - count} unavailable.")


def main(samples):
    check_selection()
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        # Ensure the module search path has non-ASCII bytes even on CI.
        plugin = base / "光颜"
        plugin.mkdir()
        for module in ROOT.glob("*.py"):
            shutil.copyfile(module, plugin / module.name)
        for directory in ("lib", "models"):
            (plugin / directory).symlink_to(ROOT / directory, target_is_directory=True)
        album = base / "旅行 照片 Zürich"
        album.mkdir()
        source = album / "样张 ' 東京 📷 01.jpg"
        original = (samples / "portrait.jpg").read_bytes()
        source.write_bytes(original)
        job = base / "job"
        job.mkdir()
        shutil.copyfile(source, job / "input.png")
        # First two invocations match the previously installed Lua panels.
        for i, settings in enumerate([
            {"LANG": "zh_CN", "LANGUAGE": "zh_CN:zh"},
            {"LANG": "zh_CN", "LANGUAGE": "zh_CN:zh", "LC_ALL": "C.UTF-8"},
            {"LANG": "zh_TW", "LANGUAGE": "zh_TW"},
            {"LANG": "en_US", "LANGUAGE": "en_US"},
            {"LANG": "xx_YY"},
        ]):
            cmd = [sys.executable, "-I", "-B"]
            if i:
                cmd.extend(["-X", "utf8"])
            cmd.extend([plugin / "main.py", job, source, "reuse" if i else "quick", "5"])
            subprocess.run(cmd, env={**CLEAN, **settings}, check=True, timeout=90)
            output = source.with_name(source.stem + "-光颜" + (f"-{i+1}" if i else "") + ".png")
            assert (job / "result").read_bytes() == os.fsencode(output)
            assert output.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
            assert not (job / "error").exists()
            assert source.read_bytes() == original
            (job / "result").unlink()
        print("Locale: all five workers saved exact multilingual paths.")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
