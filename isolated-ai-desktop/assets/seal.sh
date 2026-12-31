#!/bin/sh
set -eu
export LC_ALL=C
test -f /etc/isolated-desktop/installed
test "$(cloud-init status | head -n 1)" = 'status: done'
test "$(findmnt -no SOURCE /)" = /dev/vda1
test -z "$(findmnt -rn -S /dev/vdb || true)"
test -s /etc/netplan/50-cloud-init.yaml
test -x /usr/bin/xfdesktop
test -x /usr/bin/firefox-esr
test -x /usr/bin/wg-quick
grep -q '^desk:' /etc/passwd
test -z "$(dpkg --audit)"
if grep -qx claude /etc/isolated-desktop/application; then
    test -x /usr/bin/claude-desktop
    test -x /usr/bin/claude
    runuser -l desk -c 'claude --version' >/dev/null
fi
test -z "$(nft list tables)"
nft -c -f /etc/isolated-desktop/locked.nft
install -m 0600 /etc/isolated-desktop/locked.nft /etc/nftables.conf
systemctl enable nftables
systemctl restart nftables
nft list chain inet desktop output | grep -q 'policy drop'
touch /etc/cloud/cloud-init.disabled
cloud-init clean --seed
test ! -e /var/lib/cloud/instance/user-data.txt
test -f /etc/cloud/cloud-init.disabled
mv /etc/netplan/50-cloud-init.yaml /etc/isolated-desktop/install-only.netplan
chmod 600 /etc/isolated-desktop/install-only.netplan
test -x /usr/sbin/sshd && systemctl mask --now ssh.service ssh.socket || true
touch /etc/isolated-desktop/sealed
sync
echo SEALED
