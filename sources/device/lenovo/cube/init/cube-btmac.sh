#!/vendor/bin/sh
#
# SPDX-FileCopyrightText: 2026 The LineageOS Project
# SPDX-License-Identifier: Apache-2.0
#
# Gives the Bluetooth HAL an address that stays the same after a reset. It is
# the clock's Wi-Fi address with the bit set that says it was not given out by
# a maker, so it is nobody else's. The HAL stops without the file.

out=/data/vendor/bluedroid/macbt
net=/sys/class/net/wlan0/address
tries=0
while [ ! -s $net ] && [ $tries -lt 20 ]; do
    sleep 0.5
    tries=$((tries + 1))
done
mac=$(cat $net 2>/dev/null)
case "$mac" in
    ??:??:??:??:??:??) ;;
    *)
        # No Wi-Fi: keep the address there is, or make one up.
        [ -s $out ] && exit 0
        mac=$(od -An -N6 -tx1 /dev/urandom | sed 's/^ *//; s/ /:/g')
        ;;
esac
first=$((0x${mac%%:*}))
printf '%02x:%s\n' $(((first | 2) & 254)) "${mac#*:}" > $out
chown bluetooth:bluetooth $out
chmod 0644 $out
