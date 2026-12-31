#!/bin/sh
# Fetch the pinned upstream images. No guest disks or credentials are bundled.
set -eu
umask 077
[ "$(uname -s):$(uname -m)" = Darwin:arm64 ] || { echo 'Apple Silicon macOS required' >&2; exit 2; }
[ "$#" = 1 ] && [ -n "$1" ] || { echo 'Usage: sh images.sh PRIVATE_WORK_DIR' >&2; exit 2; }
mkdir -p "$1/images"
cd "$1/images"
get_image() {
    local alg sum url target part fallback attempt
    alg="$1"; sum="$2"; url="$3"; target="$4"
    if [ -L "$target" ]; then echo 'Refusing linked image.' >&2; exit 1; fi
    if [ -f "$target" ]; then
        printf '%s  %s\n' "$sum" "$target" | shasum -a "$alg" -c -
        return
    fi
    part="$target.partial"
    fallback="${5:-$url}"
    if [ -L "$part" ]; then exit 1; fi
    for attempt in 1 2 3; do
        if curl --proto '=https' --proto-redir '=https' -fsSL -C - --connect-timeout 20 --speed-limit 16384 --speed-time 60 --max-time 1200 "$url" -o "$part"; then
            if printf '%s  %s\n' "$sum" "$part" | shasum -a "$alg" -c -; then
                mv -n "$part" "$target"
                return
            fi
            rm -f "$part"
            echo "Digest mismatch for $target. Stop and review the upstream version." >&2
            exit 1
        else
            code=$?
            if [ "$code" = 33 ] || [ "$code" = 22 ]; then rm -f "$part"; fi
            url=$fallback
        fi
    done
    echo 'Download interrupted; retry the same command to resume.' >&2
    exit 1
}
get_image 512 659b0c994ed75fc74aeeb1b199b25c584caac2128726546343165e9b5bf5598f838cd6ed72c0a8114498722b796bb5cb3b39fce2a7c435f7f431b3ba03b10a9d \
    https://cloud.debian.org/images/cloud/trixie/20261217-2695/debian-13-generic-arm64-20261217-2695.qcow2 debian-arm64.qcow2 https://cloud.debian.org/images/cloud/trixie/latest/debian-13-generic-arm64.qcow2
get_image 256 bc3e6a2f3393836725d6a1783491a989a6f24dfbb15bc95448117d8b93977b2d \
    https://downloads.openwrt.org/releases/25.12.7/targets/armsr/armv8/openwrt-25.12.7-armsr-armv8-generic-ext4-combined-efi.img.gz router-arm64.img.gz
get_image 256 10380bc7e628ab16c5a946894b42739d8ed00eebdb41b963776e14e689ece711 https://downloads.openwrt.org/releases/25.12.7/targets/armsr/armv8/openwrt-25.12.7-armsr-armv8-generic-kernel.bin generic-kernel.bin
gzip -t router-arm64.img.gz
if [ -L router-arm64.img ]; then exit 1; fi
if [ -f router-arm64.img ]; then
    gzip -dc router-arm64.img.gz | cmp - router-arm64.img
else
    tmp=$(mktemp ./router-arm64.img.XXXXXX)
    gzip -dc router-arm64.img.gz > "$tmp"
    mv -n "$tmp" router-arm64.img
fi
echo 'Verified Debian and OpenWrt images'
