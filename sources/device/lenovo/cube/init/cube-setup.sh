#!/vendor/bin/sh
#
# SPDX-FileCopyrightText: 2026 The LineageOS Project
# SPDX-License-Identifier: Apache-2.0
#
# The installer's note for the first start. The clock's USB port only works as
# a host once Android runs, so the installer cannot reach it before it is on
# Wi-Fi. It leaves the network in the misc partition, 512 KiB in, where the
# bootloader and Android keep nothing:
#
#   LENLIN-CLOCK 1
#   kiosk 0                       leave Kiosk Satellite out
#   adbkey <base64>               the computer's public key
#   wifi <base64> [<base64>]      the network's name and password
#   end
#
# "early" moves it to /data and erases it there. "late", once Android is up,
# joins the network and deletes it.

# A vendor shell only looks in /vendor/bin (/vendor/etc/mkshrc), and
# echo_service, am and what they call are in /system/bin.
export PATH=/system/bin:/vendor/bin

misc=/dev/block/platform/soc/11120000.mmc/by-name/misc
note=/data/misc/cube-setup
keys=/data/misc/adb/adb_keys

decoded() { printf %s "$1" | base64 -d; }

online() {
    case "$(echo_service wifi status 2>/dev/null)" in "connected to "*) return 0 ;; esac
    return 1
}

early() {
    text=$(dd if=$misc bs=4096 skip=128 count=2 2>/dev/null | tr -d '\0')
    case "$text" in
        "LENLIN-CLOCK 1
end" | "LENLIN-CLOCK 1
"*"
end") ;;
        *) return ;;
    esac
    umask 077
    printf '%s\n' "$text" > $note
    printf '%s\n' "$text" | while read -r word value _; do
        case $word in
            kiosk) setprop persist.echo.ks_install "$value" ;;
            adbkey)
                { decoded "$value"; echo; } > $keys
                chown system:shell $keys
                chmod 0640 $keys
                restorecon $keys
                ;;
        esac
    done
    sync
    dd if=/dev/zero of=$misc bs=4096 seek=128 count=2 conv=notrunc 2>/dev/null
    sync
}

late() {
    [ -f $note ] || return
    line=$(grep '^wifi ' $note)
    if [ -n "$line" ]; then
        set -- $line
        # x keeps what $() would cut off the end.
        name=$(decoded "$2"; echo x)
        name=${name%x}
        password=$(decoded "$3"; echo x)
        password=${password%x}
        tries=0
        while [ $tries -lt 4 ]; do
            if [ -n "$password" ]; then
                echo_service wifi connect "$name" "$password" >/dev/null 2>&1
            else
                echo_service wifi connect "$name" >/dev/null 2>&1
            fi
            waited=0
            while [ $waited -lt 10 ]; do
                online && break 2
                sleep 3
                waited=$((waited + 1))
            done
            tries=$((tries + 1))
        done
    fi
    rm -f $note
    online || am start -a android.settings.WIFI_SETTINGS >/dev/null 2>&1
}

case "$1" in early) early ;; late) late ;; esac
exit 0
