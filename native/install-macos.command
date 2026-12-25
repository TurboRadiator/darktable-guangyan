#!/bin/bash
set -eu
here="$(cd "$(dirname "$0")" && pwd -P)"
if [ "$(uname -m)" != arm64 ]; then
  echo 'Apple Silicon required. Use a native terminal outside Rosetta.' >&2
  exit 1
fi
# Finder cannot rely on shell activation or the current working directory.
for base in "${CONDA_PYTHON_EXE:-}" "$HOME/miniforge3/bin/python" /opt/homebrew/Caskroom/miniforge/base/bin/python /opt/miniforge3/bin/python; do
  if [ -f "$base" ] && [ -x "$base" ]; then
    exec "$base" -I -B -X utf8 "$here/setup.py" "$@"
  fi
done
echo 'Install Miniforge3 arm64 or run this script in an activated Miniforge terminal.' >&2
exit 1
