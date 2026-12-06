#!/bin/bash
# OPTIONAL: makes the Pi broadcast its own Wi-Fi network so your phone can
# reach the Mission Controller with no other network. Skip this if your Pi
# already does this.
#
# NOTE: this uses the Pi's Wi-Fi radio as the hotspot, so the Pi will no
# longer connect to other Wi-Fi networks (use Ethernet if you need internet).
# The Pi gets the fixed address 192.168.1.50, which is what the Android app
# is currently built to use (MissionPollingService.kt), so the app needs no
# changes.   Usage:   bash deploy/setup_hotspot.sh "NetworkName" "password-8-chars-min"
set -euo pipefail

SSID="${1:-}"; PASS="${2:-}"
if [ -z "$SSID" ] || [ "${#PASS}" -lt 8 ]; then
    echo "usage: bash deploy/setup_hotspot.sh \"NetworkName\" \"password (8+ chars)\""; exit 1
fi

sudo nmcli connection delete wildlife-hotspot 2>/dev/null || true
sudo nmcli connection add type wifi ifname wlan0 con-name wildlife-hotspot autoconnect yes \
    ssid "$SSID" 802-11-wireless.mode ap 802-11-wireless.band bg \
    ipv4.method shared ipv4.addresses 192.168.1.50/24 \
    wifi-sec.key-mgmt wpa-psk wifi-sec.psk "$PASS"
sudo nmcli connection up wildlife-hotspot

echo "Hotspot '$SSID' is up. Phone: join it, then the app reaches http://192.168.1.50:8000/"
echo "(If the Pi is also plugged into a router on a 192.168.1.x network, the addresses will clash -- tell me.)"
