#!/bin/sh
set -eu
# Docker Desktop may expose a bind-mounted hook as executable on a noexec mount.
# Copy it into the container, explicitly source it via the official entrypoint.
cp /payment-lab-init-roles.sh /docker-entrypoint-initdb.d/10-roles.sh
chmod 0644 /docker-entrypoint-initdb.d/10-roles.sh
exec /usr/local/bin/docker-entrypoint.sh "$@"
