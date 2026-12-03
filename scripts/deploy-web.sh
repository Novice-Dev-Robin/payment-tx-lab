#!/usr/bin/env bash
set -euo pipefail
if [[ $(id -u) != 0 || $# != 1 ]]; then
  echo 'Usage (new web VM): sudo bash deploy-web.sh /absolute/web.env' >&2; exit 1
fi
env_file=$1
[[ $env_file == /* && -f $env_file && $(stat -c %a "$env_file") == 600 ]] || exit 1
[[ $(cat /etc/payment-lab-role) == web ]] || exit 1
if docker container inspect payment-lab-web >/dev/null 2>&1; then
  echo 'Existing web container; review replacement separately' >&2; exit 1
fi
[[ $(docker image inspect payment-lab-web:local --format '{{.Os}}/{{.Architecture}}') == linux/amd64 ]] || exit 1
docker run -d --name payment-lab-web --restart unless-stopped --network host \
  --log-driver local --log-opt max-size=10m --log-opt max-file=3 \
  --security-opt no-new-privileges --memory 256m --env-file "$env_file" payment-lab-web:local

