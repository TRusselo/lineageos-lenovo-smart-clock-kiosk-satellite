#!/vendor/bin/sh
#
# SPDX-FileCopyrightText: 2026 The LineageOS Project
# SPDX-License-Identifier: Apache-2.0
#
# System updates. The clock has no recovery, but two slots: a release zip goes
# into the one that is not running, by the zip's own update-binary.
#
#   install FOLDER   install FOLDER/update.zip and restart into it. FOLDER is
#                    EchoService's, for Kiosk Satellite, or that of LineageOS's
#                    Updater, on a clock without Kiosk Satellite. The outcome
#                    goes to FOLDER/result, as twrp-update.sh does it.
#   guard            at every start: an updated system that is not up after 15
#                    minutes gives way to the one before it. The bootloader
#                    only does that by itself after several failed starts.

# A vendor shell only looks in /vendor/bin.
export PATH=${CUBE_PATH:-/system/bin:/vendor/bin}
umask 022
DIRS=${CUBE_DIRS:-/data/system/echo-ota /data/lineageos_updates/install}

finish() {
    echo "result: $*"
    echo "$*" >"$DIR/result.new"
    mv "$DIR/result.new" "$DIR/result"
    sync
}

install() {
    DIR=$1
    [ -d "$DIR" ] || exit 0
    exec >>"$DIR/twrp.log" 2>&1
    echo "=== $(date)"
    [ -f "$DIR/update.zip" ] || { finish "failed update.zip is missing"; exit 0; }
    [ -f "$DIR/update-binary" ] || { finish "failed update-binary is missing"; exit 0; }
    case "$(getprop ro.boot.slot_suffix)" in _a) other=_b ;; *) other=_a ;; esac
    # For the guard. Another slot's name does nothing.
    echo $other >"$DIR/trial"
    out=$DIR/update.out
    : >"$out"
    sh "$DIR/update-binary" 3 1 "$DIR/update.zip" >>"$out" 2>&1
    rc=$?
    cat "$out"
    why=$(sed -n 's/^ui_print ERROR: //p' "$out" | tail -n 1)
    rm -f "$out"
    if [ $rc -ne 0 ]; then
        rm -f "$DIR/trial"
        finish "failed ${why:-updater exited with $rc}"
        exit 0
    fi
    finish "ok"
    reboot
}

guard() {
    slot=$(getprop ro.boot.slot_suffix)
    found=
    for DIR in $DIRS; do
        [ "$(cat "$DIR/trial" 2>/dev/null)" = "$slot" ] && found="$found $DIR"
    done
    [ -n "$found" ] || exit 0
    waited=0
    while [ "$(getprop sys.boot_completed)" != 1 ]; do
        if [ $waited -ge 90 ]; then
            for DIR in $found; do
                finish "failed the new system did not start, so the clock went back"
                rm -f "$DIR/trial"
            done
            case $slot in _a) bootctl set-active-boot-slot 1 ;; _b) bootctl set-active-boot-slot 0 ;; esac
            sync
            reboot
            exit 0
        fi
        sleep 10
        waited=$((waited + 1))
    done
    for DIR in $found; do rm -f "$DIR/trial"; done
}

case "$1" in install) install "$2" ;; guard) guard ;; esac
exit 0
