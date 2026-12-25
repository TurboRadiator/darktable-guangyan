"""Create private per-run folders without a platform shell utility."""

import re
import sys
from pathlib import Path


def job(action, path):
    path = Path(path)
    if not path.is_absolute() or not re.fullmatch(r"guangyan-[a-f0-9-]{8,50}", path.name):
        raise ValueError("invalid temporary directory")
    if action == "create":
        path.mkdir(mode=0o700)
    elif action == "close":
        # Deliberately non-recursive and only called for empty job directories.
        path.rmdir()
    else:
        raise ValueError("invalid job operation")


if __name__ == "__main__":
    job(*sys.argv[1:])
