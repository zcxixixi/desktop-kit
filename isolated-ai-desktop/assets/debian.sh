#!/bin/sh
# Only on a new, disposable Debian 13 image created for this installation.
set -eu
export DEBIAN_FRONTEND=noninteractive
[ -s /etc/isolated-desktop/instance ] && [ ! -e /etc/isolated-desktop/sealed ]
. /etc/os-release
[ "$ID" = debian ] && [ "$VERSION_ID" = 13 ]
case "$(dpkg --print-architecture)" in arm64|amd64) true ;; *) exit 1 ;; esac
progress() { printf "%s\n" "$1" >/run/desktop-install-step; printf "KIT_STEP %s\n" "$1"; }
progress repositories
systemctl mask --now ssh.socket ssh.service
if [ -e /etc/apt/sources.list.d/debian.sources ]; then mv /etc/apt/sources.list.d/debian.sources /etc/apt/sources.list.d/debian.sources.orig; fi
if [ -e /etc/apt/sources.list ]; then mv /etc/apt/sources.list /etc/apt/sources.list.orig; fi
apt-get -o APT::Update::Error-Mode=any update
apt-get -y --no-install-recommends install qemu-guest-agent
systemctl start qemu-guest-agent
progress desktop
apt-get -y --no-install-recommends install \
  xfce4 xfce4-terminal xserver-xorg xserver-xorg-video-fbdev xserver-xorg-input-libinput \
  lightdm lightdm-gtk-greeter dbus-x11 x11-xserver-utils xauth xfonts-base \
  firefox-esr firefox-esr-l10n-zh-cn fonts-noto-cjk fonts-noto-color-emoji fonts-dejavu-core \
  ibus-libpinyin ibus-gtk ibus-gtk3 ibus-gtk4 im-config xdg-user-dirs locales spice-vdagent \
  sudo nftables ca-certificates curl gnupg git mousepad thunar-volman gvfs adwaita-icon-theme \
  mate-polkit xfce4-notifyd libgl1-mesa-dri libglx-mesa0 desktop-base x11-utils libglib2.0-bin \
  dbus-user-session xfce4-screensaver iso-codes xdg-utils xdg-desktop-portal-gtk wmctrl \
  gnome-keyring libpam-gnome-keyring wireguard-tools iproute2 iputils-ping systemd-resolved
progress locales
sed -i -e 's/^# *zh_CN.UTF-8 UTF-8/zh_CN.UTF-8 UTF-8/' -e 's/^# *en_US.UTF-8 UTF-8/en_US.UTF-8 UTF-8/' /etc/locale.gen
locale-gen
lang=$(cat /etc/isolated-desktop/locale)
update-locale LANG="$lang"
if [ "$(cat /etc/isolated-desktop/application)" = claude ]; then
    progress signed-packages
    install -d -m 755 /etc/apt/keyrings
    for pkg in claude-code claude-desktop; do
        case "$pkg" in
          claude-code) keyurl=https://downloads.claude.ai/keys/claude-code.asc ;;
          claude-desktop) keyurl=https://downloads.claude.ai/claude-desktop/key.asc ;;
        esac
        key=$(mktemp)
        curl -fsSL --proto '=https' --proto-redir '=https' --connect-timeout 15 --max-time 75 --retry 2 "$keyurl" -o "$key"
        fpr=$(gpg --batch --show-keys --with-colons "$key" | awk -F: '$1=="pub"{n++} $1=="fpr" && !first{first=$10} END{if(n==1)print first}')
        [ "$fpr" = 31DDDE24DDFAB679F42D7BD2BAA929FF1A7ECACE ] || { progress unexpected-key; exit 3; }
        install -m 0644 "$key" "/etc/apt/keyrings/$pkg.asc"
        rm -f "$key"
        printf 'deb [signed-by=/etc/apt/keyrings/%s.asc] https://downloads.claude.ai/%s/apt/stable stable main\n' "$pkg" "$pkg" >"/etc/apt/sources.list.d/$pkg.list"
    done
    apt-get -o APT::Update::Error-Mode=any update
    apt-get -y install claude-code claude-desktop
    test -x /usr/bin/claude-desktop && test -x /usr/bin/claude
fi
progress verify
modprobe wireguard
command -v wg-quick
command -v resolvconf
command -v nft
command -v firefox-esr
install -d -o desk -g desk -m 0700 /home/desk/.config
if [ "$lang" = zh_CN.UTF-8 ]; then deskname=桌面; else deskname=Desktop; fi
deskdir="/home/desk/$deskname"
install -d -o desk -g desk -m 0755 "$deskdir"
runuser -u desk -- env HOME=/home/desk LANG="$lang" dbus-run-session -- sh -ec '
  xdg-user-dirs-update
  xdg-mime default firefox-esr.desktop x-scheme-handler/http
  xdg-mime default firefox-esr.desktop x-scheme-handler/https
  gsettings set org.freedesktop.ibus.general.hotkey triggers "[\"<Super>space\", \"<Control><Shift>space\"]"
  if [ "$LANG" = zh_CN.UTF-8 ]; then
    gsettings set org.freedesktop.ibus.general preload-engines "[\"xkb:us::eng\", \"libpinyin\"]"
  fi
'
for item in firefox-esr.desktop com.anthropic.Claude.desktop; do
    if [ -f "/usr/share/applications/$item" ]; then
        install -m 0755 -o desk -g desk "/usr/share/applications/$item" "$deskdir/$item"
        runuser -u desk -- env HOME=/home/desk dbus-run-session -- gio set -t string "$deskdir/$item" metadata::xfce-exe-checksum "$(sha256sum "$deskdir/$item"|cut -d' ' -f1)" || true
    fi
done
apt-get clean
test -z "$(dpkg --audit)"
systemctl set-default graphical.target
systemctl enable lightdm.service
systemctl enable nftables.service
touch /etc/isolated-desktop/installed
progress installed
