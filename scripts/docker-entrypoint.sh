#!/bin/sh
# Hosts mount volumes as root. Hand the data folder to `app`, then drop root.
set -e
DATA_DIR=${DATA_DIR:-/data}
mkdir -p "$DATA_DIR"
if [ "$(id -u)" = "0" ]; then
    chown -R app:app "$DATA_DIR"
    exec setpriv --reuid=app --regid=app --init-groups "$@"
fi
exec "$@"
