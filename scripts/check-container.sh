#!/bin/bash
# Run the image as the host would: 1 GB of memory, no network for the model, a volume.
set -euo pipefail

start() {
    docker rm -f desk >/dev/null 2>&1 || true
    docker run -d --name desk --memory=1g --memory-swap=1g -p 8000:8000 -v desk-data:/data supportdesk >/dev/null
    for _ in $(seq 60); do
        if curl -sf localhost:8000/api/health -o health.json; then return; fi
        sleep 1
    done
    docker logs desk
    exit 1
}

start
cat health.json; echo
start
cat health.json; echo
python3 - <<'PY'
import json
h = json.load(open("health.json"))
assert h["embeddings"] is True, "the model did not load"
assert h["starts"] == 2, "the volume did not keep its data"
PY
test "$(docker exec desk stat -c %U /proc/1)" = app || { echo "running as root"; exit 1; }
echo "peak memory: $(( $(docker exec desk cat /sys/fs/cgroup/memory.peak) / 1048576 )) MB of 1024"
time docker stop desk
