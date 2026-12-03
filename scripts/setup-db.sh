#!/usr/bin/env bash
set -euo pipefail
if [[ $(id -u) != 0 || $# != 4 ]]; then
  echo 'Usage (new DB VM): sudo bash setup-db.sh /absolute/db.env DB_PRIVATE_IPV4 APP01_IPV4 APP02_IPV4' >&2; exit 1
fi
env_file=$1
bind_address=$2
[[ $env_file == /* && -f $env_file && $(stat -c %a "$env_file") == 600 ]] || exit 1
python3 - "$bind_address" "$3" "$4" <<'PY'
import ipaddress
import sys
addresses = [ipaddress.IPv4Address(value) for value in sys.argv[1:]]
if len(set(addresses)) != 3 or any(x.is_loopback or x.is_unspecified or x.is_multicast for x in addresses):
    raise SystemExit('Require three distinct unicast VM IPv4 addresses')
PY
[[ $(cat /etc/payment-lab-role) == db ]] || exit 1
if docker container inspect payment-lab-db >/dev/null 2>&1 || docker volume inspect payment-lab-pgdata >/dev/null 2>&1; then
  echo 'Existing DB container or volume; refuse to reinitialize or overwrite' >&2; exit 1
fi
project_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
image=postgres:18.4-bookworm@sha256:882236b897e39051d2368c5ccc6cda944904723506b2dfc97f2a8f5bc9afa382
docker pull --platform linux/amd64 "$image"
[[ $(docker image inspect "$image" --format '{{.Os}}/{{.Architecture}}') == linux/amd64 ]] || exit 1
install -d -m 755 /etc/payment-lab
python3 - "$project_dir/config/postgres/pg_hba.conf.template" "$3" "$4" <<'PY'
from pathlib import Path
import sys
template = Path(sys.argv[1]).read_text()
target = Path('/etc/payment-lab/pg_hba.conf')
# Never silently replace an existing access policy.
with target.open('x') as handle:
    handle.write(template.replace('${APP01_IP}', sys.argv[2]).replace('${APP02_IP}', sys.argv[3]))
target.chmod(0o644)
PY
docker volume create --label project=payment-lab payment-lab-pgdata
docker run -d --name payment-lab-db --restart unless-stopped --network host \
  --entrypoint sh \
  --security-opt no-new-privileges --memory 3g --env-file "$env_file" \
  --log-driver local --log-opt max-size=10m --log-opt max-file=3 \
  --health-cmd 'PGPASSWORD="$APP_DB_PASSWORD" psql -X -h 127.0.0.1 -U payment_lab_app -d payment_lab_test -Atqc "SELECT 1" >/dev/null' \
  --health-interval 10s --health-timeout 5s --health-retries 6 --health-start-period 20s \
  -e POSTGRES_DB=payment_lab_test -e POSTGRES_USER=postgres \
  -e POSTGRES_INITDB_ARGS=--auth-host=scram-sha-256 \
  --mount type=volume,source=payment-lab-pgdata,target=/var/lib/postgresql \
  --mount "type=bind,source=$project_dir/config/postgres/init-roles.sh,target=/payment-lab-init-roles.sh,readonly" \
  --mount "type=bind,source=$project_dir/config/postgres/entrypoint.sh,target=/payment-lab-entrypoint.sh,readonly" \
  --mount type=bind,source=/etc/payment-lab/pg_hba.conf,target=/etc/postgresql/pg_hba.conf,readonly \
  "$image" /payment-lab-entrypoint.sh postgres \
  -c "listen_addresses=127.0.0.1,$bind_address" -c password_encryption=scram-sha-256 \
  -c hba_file=/etc/postgresql/pg_hba.conf -c max_connections=40 \
  -c shared_buffers=256MB -c timezone=UTC

