"""Use the active code and colour tables, but share the installed runtime and user LUTs."""

from pathlib import Path

CODE = Path(__file__).resolve().parent
SLOTS = ".guangyan-updates"
BASE = CODE.parent.parent if CODE.parent.name == SLOTS else CODE
