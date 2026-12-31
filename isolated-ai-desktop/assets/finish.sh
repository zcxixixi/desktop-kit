#!/bin/sh
# Runs once, after cloud-final exits. The host removes the installation NIC at shutdown.
set -eu
trap 'echo KIT_FAILED >/dev/ttyS0 2>/dev/null || true; systemctl poweroff --no-block' EXIT
/usr/local/sbin/seal-desktop
systemctl disable kit-finish.service
sync
echo KIT_SEALED >/dev/ttyS0
trap - EXIT
systemctl poweroff --no-block
