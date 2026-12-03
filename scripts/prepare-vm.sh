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
python3 - "$management_cidr" "$@" <<'PY'
import ipaddress
import sys
network = ipaddress.IPv4Network(sys.argv[1], strict=True)
if network.prefixlen != 32:
    raise SystemExit('Use the observed SSH management source as an IPv4 /32')
for peer in sys.argv[2:]:
    ipaddress.IPv4Address(peer)
PY
[[ $(uname -s) == Linux && $(uname -m) == x86_64 ]] || { echo 'Requires Linux x86_64' >&2; exit 1; }
if [[ -e /etc/payment-lab-role ]]; then
  echo 'VM already prepared; review current rules instead of overwriting them' >&2
  exit 1
fi
if command -v docker >/dev/null && [[ -n $(docker ps -aq) ]]; then
  echo 'Existing containers detected; refuse to change this VM' >&2
  exit 1
fi
if command -v ufw >/dev/null && [[ $(ufw status) == *'Status: active'* ]]; then
  echo 'Existing firewall detected; refuse to overwrite it' >&2
  exit 1
fi
if [[ $role == app && $# != 1 ]] || [[ $role == db && $# != 2 ]] || [[ $role == web && $# != 0 ]]; then
  echo 'web needs no peer; app needs web IP; db needs both app IPs' >&2
  exit 1
fi
apt-get update
export LC_ALL=C
packages=()
for package in docker.io ufw curl; do
  version=$(apt-cache policy "$package" | awk '/Candidate:/ {print $2}')
  [[ -n $version && $version != '(none)' ]] || exit 1
  packages+=("$package=$version")
done
printf 'Installing exact package candidates: %s\n' "${packages[*]}"
DEBIAN_FRONTEND=noninteractive apt-get install -y "${packages[@]}"
systemctl enable --now docker
# If a fresh SSH connection cannot be verified, the firewall is disabled after 3 minutes.
# The caller must cancel this timer only AFTER a successful fresh SSH connection.
systemd-run --unit=payment-lab-ufw-rollback --on-active=180s \
  --timer-property=AccuracySec=1s /usr/sbin/ufw disable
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
install -d -m 755 /var/lib/payment-lab
dpkg-query -W -f='${Package}\t${Version}\n' docker.io ufw curl containerd runc \
  > /var/lib/payment-lab/packages.tsv
docker --version
ufw status

