#!/usr/bin/env bash
set -euo pipefail
# Execute only on a NEW task VM, after Terraform apply and SSH login.
if [[ $(id -u) != 0 || $# -lt 2 ]]; then
  echo 'Usage: sudo bash prepare-vm.sh web|app|db MANAGEMENT_CIDR [ALLOWED_PEER_IPV4 ...]' >&2
  exit 1
fi
role=$1
management_cidr=$2
shift 2
case "$role" in web|app|db) ;; *) echo 'Unknown role' >&2; exit 1;; esac
[[ $management_cidr =~ ^[0-9.]+/[0-9]+$ && $management_cidr != '0.0.0.0/0' ]] || exit 1
[[ $(uname -s) == Linux && $(uname -m) == x86_64 ]] || { echo 'Requires Linux x86_64' >&2; exit 1; }
if [[ -e /etc/payment-lab-role ]]; then
  echo 'VM already prepared; review current rules instead of overwriting them' >&2
  exit 1
fi
if command -v docker >/dev/null && [[ -n $(docker ps -aq) ]]; then
  echo 'Existing containers detected; refuse to change this VM' >&2
  exit 1
fi
if command -v ufw >/dev/null && ufw status | head -1 | grep -q 'Status: active'; then
  echo 'Existing firewall detected; refuse to overwrite it' >&2
  exit 1
fi
if [[ $role == app && $# != 1 ]] || [[ $role == db && $# != 2 ]] || [[ $role == web && $# != 0 ]]; then
  echo 'web needs no peer; app needs web IP; db needs both app IPs' >&2
  exit 1
fi
for peer in "$@"; do [[ $peer =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]] || exit 1; done
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y docker.io ufw curl
systemctl enable --now docker
ufw default deny incoming
ufw default allow outgoing
ufw allow from "$management_cidr" to any port 22 proto tcp
case "$role" in
  web) ufw allow from "$management_cidr" to any port 80 proto tcp ;;
  app) ufw allow from "$1/32" to any port 8080 proto tcp ;;
  db) for peer in "$@"; do ufw allow from "$peer/32" to any port 5432 proto tcp; done ;;
esac
# Host-network containers are intentional: no Docker published-port/UFW bypass.
ufw --force enable
printf '%s\n' "$role" > /etc/payment-lab-role
docker --version
ufw status

