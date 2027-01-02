#!/usr/bin/env bash
# Build online from committed project files only, run the trials offline.
set -euo pipefail
cd "$(dirname "$0")/.."
image=$(git archive HEAD effectport tests lab.py integration/replay.Dockerfile |
    docker build -q -f integration/replay.Dockerfile -)
docker run --rm --network none --read-only --cap-drop ALL \
    --security-opt no-new-privileges --shm-size=512m --tmpfs /tmp:rw,nosuid,size=512m \
    --pids-limit 512 --memory 2g --user 10001:10001 "$image"
