#!/bin/bash
# Removes Predator Control and gives fans and power back to Ubuntu. Your settings stay in /var/lib/predator-control.
[ "$(id -u)" = 0 ] || { echo "Run with pkexec or sudo"; exit 1; }
systemctl disable --now predator-control
rm -f /etc/systemd/system/predator-control.service /etc/modprobe.d/predator-control.conf \
  /usr/local/share/applications/predator-control.desktop /usr/local/share/icons/hicolor/256x256/apps/predator-control.png
rm -rf /usr/local/lib/predator-control
systemctl daemon-reload
modprobe -r acer_wmi; modprobe acer_wmi
echo removed
