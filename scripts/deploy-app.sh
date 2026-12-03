#!/usr/bin/env bash
set -euo pipefail
if [[ $(id -u) != 0 || $# != 2 ]]; then
  echo 'Usage (new app VM): sudo bash deploy-app.sh /absolute/app.env app-01|app-02' >&2
  exit 1
fi
env_file=$1
instance=$2
[[ $env_file == /* && -f $env_file && $instance =~ ^app-0[12]$ ]] || exit 1
[[ $(stat -c %a "$env_file") == 600 ]] || { echo 'Require env file mode 600' >&2; exit 1; }
[[ $(cat /etc/payment-lab-role) == app ]] || exit 1
if docker container inspect payment-lab-app >/dev/null 2>&1; then
  echo 'Existing app container; review replacement separately' >&2; exit 1
fi
docker image inspect payment-lab-back:local --format 'Image={{.Id}} Platform={{.Os}}/{{.Architecture}}'
[[ $(docker image inspect payment-lab-back:local --format '{{.Os}}/{{.Architecture}}') == linux/amd64 ]] || exit 1
docker run -d --name payment-lab-app --restart unless-stopped --network host \
  --read-only --tmpfs /tmp:rw,nosuid,noexec,size=128m --cap-drop ALL \
  --security-opt no-new-privileges --memory 1400m \
  --log-driver local --log-opt max-size=10m --log-opt max-file=3 \
  --env-file "$env_file" -e "APP_INSTANCE_ID=$instance" payment-lab-back:local

