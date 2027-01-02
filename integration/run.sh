#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
root=$PWD
python3.12 -m unittest discover -s tests
if [[ "${GITHUB_ACTIONS:-}" == true ]]; then
    # Ubuntu stops ordinary users from isolating programs. This runner is thrown away afterwards.
    command -v bwrap > /dev/null || { sudo apt-get update -qq; sudo apt-get install -y -qq bubblewrap > /dev/null; }
    sudo sysctl -q -w kernel.apparmor_restrict_unprivileged_userns=0
    # Its profile for bubblewrap also stops the sandbox from giving the mail server an address of its own.
    sudo apparmor_parser -R /etc/apparmor.d/bwrap-userns-restrict 2> /dev/null || true
fi
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
checkout() {
    git init -q "$work/$1"
    git -C "$work/$1" fetch -q --depth 1 "https://github.com/$2.git" "$3"
    git -C "$work/$1" checkout -q --detach "$3"
}
checkout ink pigontech/inkvoice 7cd15cba3eb936bbd53ac415bd3eb7f4f2bf4a12
cp integration/ink.ts "$work/ink/packages/backend/src/ep.ts"
(cd "$work/ink" && bun install --frozen-lockfile --ignore-scripts && cd packages/frontend && bun run build)
checkout node JlordS32/invoice-app 78d728cd8cc6a20cbc00505e2230729c1ac9f189
checkout machine davidtorcivia/invoice-machine abc8b466fdb9e56a7dba1075ee292fc34365a410
export UV_CACHE_DIR="${UV_CACHE_DIR:-$work/uvcache}"
uv venv --python python3.12 "$work/venv"
uv pip install --python "$work/venv/bin/python" -r integration/requirements.txt "$work/machine" .
if [[ -n "${EFFECTPORT_MODEL:-}" ]]; then
    uv pip install --python "$work/venv/bin/python" '.[learning]'
fi
cp integration/app.ts "$work/node/ep.ts"
cd "$work/node"
npm ci --no-audit --no-fund --cache "$work/npm"
npm run build
cd "$work/machine/frontend"
npm ci --no-audit --no-fund --cache "$work/npm"
npm run build
cp -R dist ../invoice_machine/static
ln -s "$work/venv" "$work/machine/.venv"
cd "$work"
"$work/venv/bin/python" "$root/integration/check.py" "$work/node" "$work/ink/packages/backend/src"
# A missing browser or sandbox must fail here rather than skip.
# Each file runs by itself, four at a time. xargs fails if any of them does.
export EFFECTPORT_BROWSER=1 EFFECTPORT_SANDBOX=1 root work
find "$root/tests" -name 'test_*.py' -print0 | xargs -0 -n 1 -P 4 bash -c '
    name=$(basename "$1")
    if out=$("$work/venv/bin/python" -m unittest discover -s "$root/tests" -p "$name" 2>&1); then
        echo "$name: $(grep -E "^Ran " <<< "$out"), $(tail -n 1 <<< "$out")"
    else
        printf "%s FAILED\n%s\n" "$name" "$out"
        exit 1
    fi' _
"$work/venv/bin/python" "$root/integration/learn.py" "$work"
"$work/venv/bin/python" "$root/integration/whole_apps.py" "$work"
"$work/venv/bin/python" "$root/integration/faults.py" "$work"
