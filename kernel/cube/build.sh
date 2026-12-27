#!/usr/bin/env bash
# Build the Lenovo Smart Clock's kernel package, which the image takes as a
# finished file (blobs/cube/kernel.txt). README.md says where the source is.
#
# usage: kernel/cube/build.sh <patched kernel source> <toolchains> <output folder> <version>
#
# <toolchains> holds LineageOS's aarch64-linux-android-4.9 and
# arm-linux-androideabi-4.9. Needs what Ubuntu 18.04 has: GNU Make 4.1 and a
# host GCC older than 10.
set -euo pipefail

[[ $# -eq 4 && -f "$1/Makefile" && -d "$2/aarch64" ]] || { sed -n '5p' "$0" >&2; exit 2; }
HERE="$(cd "$(dirname "$0")" && pwd)"
SRC="$(realpath "$1")"; TC="$(realpath "$2")"; mkdir -p "$3"; OUT="$(realpath "$3")"; VERSION="$4"
export PATH="$TC/aarch64/aarch64-linux-android-4.9/bin:$TC/arm/arm-linux-androideabi-4.9/bin:$PATH"
export KBUILD_BUILD_USER=build KBUILD_BUILD_HOST=cube KBUILD_BUILD_TIMESTAMP="Thu Jan  1 00:00:00 UTC 2026"
mk() {
  make -C "$SRC" O="$OUT/obj" ARCH=arm64 CROSS_COMPILE=aarch64-linux-android- \
    CROSS_COMPILE_ARM32=arm-linux-androideabi- "$@"
}

mkdir -p "$OUT/obj"
cat "$HERE/config" "$HERE/cube-los181.fragment" >"$OUT/obj/.config"
mk olddefconfig
# An option the kernel does not know, or that needs another one, is dropped
# without a word.
while IFS= read -r line; do
  [[ "$line" == CONFIG_* ]] || continue
  grep -qxF "$line" "$OUT/obj/.config" || { echo "ERROR: not in the config: $line" >&2; exit 1; }
done <"$HERE/cube-los181.fragment"
mk -j"$(nproc)" Image.gz-dtb modules

PKG="$OUT/cube-kernel"
rm -rf "$PKG"; mkdir -p "$PKG/modules"
cp "$OUT/obj/arch/arm64/boot/Image.gz-dtb" "$PKG/"
for module in wlan_drv_gen4_mt7668 btmtksdio; do
  file="$(find "$OUT/obj/drivers" -name "$module.ko" -print -quit)"
  [[ -n "$file" ]] || { echo "ERROR: $module.ko was not built" >&2; exit 1; }
  aarch64-linux-android-strip --strip-debug -o "$PKG/modules/$module.ko" "$file"
done
mk INSTALL_HDR_PATH="$PKG" headers_install
find "$PKG" \( -name .install -o -name ..install.cmd \) -delete
tar -C "$OUT" --sort=name --owner=0 --group=0 --numeric-owner --mtime=2026-01-01 -cf - cube-kernel |
  gzip -n >"$OUT/cube-kernel-$VERSION.tar.gz"
sha256sum "$OUT/cube-kernel-$VERSION.tar.gz"
