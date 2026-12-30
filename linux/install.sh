#!/bin/bash
# Install or update Predator Control: pkexec bash install.sh      Undo everything: pkexec bash uninstall.sh
set -eu
[ "$(id -u)" = 0 ] || { echo "Run with pkexec or sudo"; exit 1; }
[ "$(cat /sys/class/dmi/id/product_name)" = "Predator PH16-71" ] || { echo "Only for the PH16-71"; exit 1; }
src=$(dirname "$(readlink -f "$0")"); user=${PKEXEC_UID:-${SUDO_UID:?}}; lib=/usr/local/lib/predator-control
install -d "$lib" /usr/local/share/applications /usr/local/share/icons/hicolor/256x256/apps
install -m 644 "$src"/{governor,predatord,predator_control}.py "$lib/"
install -m 644 "$src/predator-control.desktop" /usr/local/share/applications/
install -m 644 "$src/predator-control.png" /usr/local/share/icons/hicolor/256x256/apps/
install -m 644 "$src/predator-control.service" /etc/systemd/system/
install -d -o "$user" /var/lib/predator-control
# Ubuntu's Acer driver has fan control but doesn't switch it on for this model.
# 0x1c26 = what it already uses here (wifi 0x2, bluetooth 0x4, hotkeys 0x20, modes 0x400, sensors 0x800) + fans 0x1000
echo "options acer_wmi force_caps=0x1c26" > /etc/modprobe.d/predator-control.conf
if [ "$(cat /sys/module/acer_wmi/parameters/force_caps 2>/dev/null)" != 7206 ]; then
  systemctl stop predator-control 2>/dev/null || true
  modprobe -r acer_wmi; modprobe acer_wmi
fi
systemctl daemon-reload
systemctl enable predator-control
systemctl restart predator-control
echo installed
