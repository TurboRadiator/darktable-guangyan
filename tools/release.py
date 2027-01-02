"""Generate release.json from the runtime tracked for the next main commit."""

import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import gy_log
from gy_update import RUNTIME, fingerprint, parse


def main(notes):
    names = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode().split("\0")
    files = {path: (ROOT / path).read_bytes() for path in names if RUNTIME.fullmatch(path)}
    release = dict(version=gy_log.VERSION, notes=notes, sha256=fingerprint(files))
    text = json.dumps(release, ensure_ascii=False, indent=2) + "\n"
    parse(text)
    (ROOT / "release.json").write_text(text, encoding="utf-8")
    print(text, end="")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit('Usage: python tools/release.py "更新说明"')
    main(sys.argv[1])
