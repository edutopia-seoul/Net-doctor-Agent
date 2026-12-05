#!/usr/bin/env bash
set -euo pipefail

usage() {
  echo "Usage: $0 {normal|latency|loss|mixed|reset} INTERFACE [--yes]" >&2
  exit 2
}

scenario="${1:-}"
iface="${2:-}"
[[ "$scenario" =~ ^(normal|latency|loss|mixed|reset)$ ]] || usage
[[ "$iface" =~ ^[a-zA-Z0-9_.:-]+$ ]] || usage
[[ -d "/sys/class/net/$iface" && "$iface" != lo ]] || { echo "Invalid interface" >&2; exit 2; }
default_iface="$(ip -j route show default | python3 -c 'import json,sys; r=json.load(sys.stdin); print(r[0].get("dev", "") if r else "")')"
[[ "$iface" == "$default_iface" ]] || { echo "Interface differs from default route: $default_iface" >&2; exit 2; }
echo "Scenario: $scenario; interface: $iface; default route: $default_iface"
echo "Current qdisc: $(tc qdisc show dev "$iface")"
if [[ "$scenario" != normal ]]; then
  echo "Live-interface shaping and reset are disabled until exact qdisc restoration is verified." >&2
  echo "Use scripts/network_lab.py for isolated experiments." >&2
  exit 2
fi
if [[ "${3:-}" != --yes ]]; then
  read -r -p "Type interface name to continue: " reply
  [[ "$reply" == "$iface" ]] || { echo "Cancelled"; exit 2; }
fi
[[ "$EUID" -eq 0 ]] || { echo "Run explicitly with sudo for tc changes" >&2; exit 2; }

echo "No impairment applied"
if [[ -n "${SUDO_USER:-}" ]]; then
  runuser -u "$SUDO_USER" -- python3 -m netdoctor.main diagnose
else
  python3 -m netdoctor.main diagnose
fi
