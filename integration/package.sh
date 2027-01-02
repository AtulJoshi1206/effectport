#!/usr/bin/env bash
# Use an empty destination so older releases cannot enter this build.
set -euo pipefail
cd "$(dirname "$0")/.."
root=$PWD
dest=${1:?Pass an empty absolute output directory}
[[ "$dest" = /* ]] || exit 1
mkdir -p "$dest"
[[ -z "$(ls -A "$dest")" ]] || exit 1
python -m build --outdir "$dest"
python -m twine check --strict "$dest"/*
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
python -m venv "$work/env"
cd "$work"
"$work/env/bin/python" -m pip install --no-deps --no-index "$dest"/*.whl
"$work/env/bin/python" -m pip check
"$work/env/bin/python" -I - <<'PY'
from importlib.resources import files
from effectport import compare
root = files("effectport")
assert root.joinpath("screen.js").is_file()
for name in ("machine", "ink", "node"):
    assert root.joinpath("profiles", name + ".json").is_file()
assert compare({"sent":0},{"sent":None}).verdict == "unknown"
PY
"$work/env/bin/python" -m unittest discover -s "$root/tests"
"$work/env/bin/effectport" --help
"$work/env/bin/python" "$root/integration/benchmark.py"
