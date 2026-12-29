#!/system/bin/sh
#
# SPDX-FileCopyrightText: 2026 The LineageOS Project
# SPDX-License-Identifier: Apache-2.0
#
# Installs a release zip on the Lenovo Smart Clock while Android runs. It is
# the zip's META-INF/com/google/android/update-binary, and the clock's
# cube-update service runs it as root.
#
# It writes the slot the clock is not running from and nothing else. That slot
# cannot start from before the first byte until every image has read back
# right, so an update that stops half way leaves the clock as it was.

OUT=/proc/self/fd/$2
ZIP=$3
PARTS=${CUBE_PARTS:-/dev/block/platform/soc/11120000.mmc/by-name}
IMAGES="system oem vendor boot vbmeta"

say() { printf 'ui_print %s\nui_print\n' "$*" >>"$OUT"; }
fail() { say "ERROR: $*"; exit 1; }
wanted() { unzip -p "$ZIP" images.txt | while read -r name size sum; do [ "$name" = "$1" ] && echo "$size $sum"; done; }
sum() { sha256sum | cut -d' ' -f1; }

[ "$(getprop ro.product.device)" = cube ] || fail "this is for the Lenovo Smart Clock (cube)"

now=$(bootctl get-current-slot)
case "$now$(getprop ro.boot.slot_suffix)" in
    0_a) other=1 to=b ;;
    1_b) other=0 to=a ;;
    *) fail "the clock does not say which slot it runs from" ;;
esac
# The other slot may be the only one that is known to start.
bootctl is-slot-marked-successful "$now" >/dev/null || fail "the running system is not proven yet, try again in a few minutes"

say "Checking the images..."
for name in $IMAGES; do
    set -- $(wanted $name)
    [ -n "$2" ] || fail "the zip has no $name image"
    [ -e "$PARTS/${name}_$to" ] || fail "no ${name}_$to partition"
    [ "$(blockdev --getsize64 "$PARTS/${name}_$to")" -ge "$1" ] || fail "the $name partition is too small"
    [ "$(unzip -p "$ZIP" $name.img | sum)" = "$2" ] || fail "the $name image is damaged"
done

bootctl set-slot-as-unbootable $other >/dev/null || fail "slot $to could not be taken out of use"
for name in $IMAGES; do
    set -- $(wanted $name)
    say "Writing ${name}_$to"
    unzip -p "$ZIP" $name.img >"$PARTS/${name}_$to" || fail "$name could not be written"
    sync
    # So the images are read from the flash, not from memory.
    [ -n "$CUBE_PARTS" ] || echo 3 >/proc/sys/vm/drop_caches
    [ "$(head -c "$1" "$PARTS/${name}_$to" | sum)" = "$2" ] || fail "$name did not read back right"
done
bootctl set-active-boot-slot $other >/dev/null && bootctl is-slot-bootable $other >/dev/null ||
    fail "the bootloader was not told to start slot $to"
sync
say "Done. Slot $to starts next."
exit 0
