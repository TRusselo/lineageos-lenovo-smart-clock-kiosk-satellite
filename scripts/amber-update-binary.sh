#!/sbin/sh
#
# SPDX-FileCopyrightText: 2026 The LineageOS Project
# SPDX-License-Identifier: Apache-2.0
#
# Installs a release zip on the Lenovo Smart Display 8 from its TWRP. It is
# the zip's META-INF/com/google/android/update-binary, which TWRP runs, and
# common/ota/twrp-update.sh for a system update.
#
# It writes the slot that started TWRP (recovery/init.recovery.msm8x53.rc)
# and nothing else. TWRP is in the boot image, and the bootloader starts it
# only when boot matches vbmeta. So those two go last: until then an install
# that stops half way still leaves TWRP to try again with.

OUT=/proc/self/fd/$2
ZIP=$3
SLOT=${AMBER_SLOT:-/dev/block/slot}
IMAGES="system vendor product boot vbmeta"

# OUT can be a file that errors would overwrite from the start.
exec 2>>"${TMPDIR:-/tmp}/amber-update.log"

say() { printf 'ui_print %s\nui_print\n' "$*" >>"$OUT"; }
fail() { say "ERROR: $*"; exit 1; }
wanted() { unzip -p "$ZIP" images.txt | while read -r name size sum; do [ "$name" = "$1" ] && echo "$size $sum"; done; }
sum() { sha256sum | cut -d' ' -f1; }

[ "$(getprop ro.product.device)" = amber ] || fail "this is for the Lenovo Smart Display 8 (amber)"

say "Checking the images..."
for name in $IMAGES; do
    set -- $(wanted $name)
    [ -n "$2" ] || fail "the zip has no $name image"
    [ -e "$SLOT/$name" ] || fail "no $name partition. This needs the display's own TWRP"
    [ "$(blockdev --getsize64 "$SLOT/$name")" -ge "$1" ] || fail "the $name partition is too small"
    [ "$(unzip -p "$ZIP" $name.img | sum)" = "$2" ] || fail "the $name image is damaged"
done

for folder in /product /vendor /system /system_root; do umount $folder; done

# twrp-update.sh looks for this line to tell that the system was touched.
say "Patching system image unconditionally..."
for name in $IMAGES; do
    set -- $(wanted $name)
    say "Writing $name"
    # Not through dd: TWRP's stops at conv=notrunc, and a pipe hides that.
    unzip -p "$ZIP" $name.img >"$SLOT/$name" || fail "$name could not be written. Stay in TWRP and install again"
    sync
    [ -n "$AMBER_SLOT" ] || echo 3 >/proc/sys/vm/drop_caches
    [ "$(head -c "$1" "$SLOT/$name" | sum)" = "$2" ] || fail "$name did not read back right. Stay in TWRP and install again"
done
say "Done."
exit 0
