#!/usr/bin/env bash
set -euo pipefail
if [[ $(id -u) != 0 || $# != 2 ]]; then
  echo 'Usage (new DB VM): sudo bash setup-db.sh /absolute/db.env DB_PRIVATE_IPV4' >&2; exit 1
fi
env_file=$1
bind_address=$2
[[ $env_file == /* && -f $env_file && $(stat -c %a "$env_file") == 600 ]] || exit 1
[[ $bind_address =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]] || exit 1
[[ $(cat /etc/payment-lab-role) == db ]] || exit 1
if docker container inspect payment-lab-db >/dev/null 2>&1 || docker volume inspect payment-lab-pgdata >/dev/null 2>&1; then
  echo 'Existing DB container or volume; refuse to reinitialize or overwrite' >&2; exit 1
fi
project_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
docker volume create --label project=payment-lab payment-lab-pgdata
docker run -d --name payment-lab-db --restart unless-stopped --network host \
  --entrypoint sh \
  --security-opt no-new-privileges --memory 3g --env-file "$env_file" \
  -e POSTGRES_DB=payment_lab_test -e POSTGRES_USER=postgres \
  -e POSTGRES_INITDB_ARGS=--auth-host=scram-sha-256 \
  --mount type=volume,source=payment-lab-pgdata,target=/var/lib/postgresql \
  --mount "type=bind,source=$project_dir/config/postgres/init-roles.sh,target=/payment-lab-init-roles.sh,readonly" \
  --mount "type=bind,source=$project_dir/config/postgres/entrypoint.sh,target=/payment-lab-entrypoint.sh,readonly" \
  postgres:18.4-bookworm@sha256:882236b897e39051d2368c5ccc6cda944904723506b2dfc97f2a8f5bc9afa382 \
  /payment-lab-entrypoint.sh postgres -c "listen_addresses=127.0.0.1,$bind_address" -c password_encryption=scram-sha-256

