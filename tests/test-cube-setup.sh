#!/usr/bin/env bash
# The note the installer leaves for the clock's first start: read once, erased,
# and followed. The commands of Android are stand-ins that write down what they
# were asked.
set -euo pipefail
cd "$(dirname "$0")/.."
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }
mkdir "$WORK/bin"
for name in setprop am cmd chown restorecon; do
  printf '#!/bin/sh\necho "%s $*" >>"%s/asked"\n' $name "$WORK" >"$WORK/bin/$name"
done
printf '#!/bin/sh\n' | tee "$WORK/bin/sleep" >"$WORK/bin/log"
cat >"$WORK/bin/echo_service" <<S
#!/bin/sh
case "\$2" in
  connect) printf '%s|' "\$@" >>"$WORK/asked"; echo >>"$WORK/asked" ;;
  status) if [ -e "$WORK/online" ]; then echo "connected to Net, 5180 MHz, -50 dBm, 192.0.2.7"; else echo "not connected"; fi ;;
esac
S
chmod +x "$WORK"/bin/*
sed -e "s#^misc=.*#misc=$WORK/misc#; s#^note=.*#note=$WORK/note#; s#^keys=.*#keys=$WORK/keys#" \
  -e "s#/system/bin:/vendor/bin#$WORK/bin:/usr/bin:/bin#" sources/device/lenovo/cube/init/cube-setup.sh >"$WORK/setup"
# As init runs it: a vendor shell only looks in /vendor/bin, where echo_service
# and am are not. The script has to look in /system/bin itself.
run() { PATH=/usr/bin:/bin sh "$WORK/setup" "$1"; }
b64() { printf %s "$1" | base64 -w0; }
leave() {  # what the installer writes, 512 KiB into misc
  head -c 1048576 /dev/zero >"$WORK/misc"
  printf 'slots' | dd of="$WORK/misc" bs=1 seek=2048 conv=notrunc status=none
  printf '%s\n' "$@" | dd of="$WORK/misc" bs=4096 seek=128 conv=notrunc status=none
  rm -f "$WORK"/{asked,online,keys,note}; touch "$WORK/asked"
}
clean() { head -c 1048576 /dev/zero >"$WORK/want"; printf 'slots' | dd of="$WORK/want" bs=1 seek=2048 conv=notrunc status=none
  cmp -s "$WORK/misc" "$WORK/want"; }

name="It's a \"Net\" \$HOME \\ ü" pass="p' w\$(x)\`y\`"
leave "LENLIN-CLOCK 1" "kiosk 0" "adbkey $(b64 'QAAAAkey me@pc')" "wifi $(b64 "$name") $(b64 "$pass")" end
run early
grep -qx 'setprop persist.echo.ks_install 0' "$WORK/asked" || fail "no tablet setting"
[[ "$(cat "$WORK/keys")" == 'QAAAAkey me@pc' ]] || fail "no adb key"
clean || fail "the note is still in misc, or something else there changed"
[[ "$(stat -c %a "$WORK/note")" == 600 ]] || fail "others can read the password"
touch "$WORK/online"
run late
grep -qxF "wifi|connect|$name|$pass|" "$WORK/asked" || fail "wrong network: $(cat "$WORK/asked")"
[[ ! -e "$WORK/note" ]] || fail "the password is still on the clock"
! grep -q WIFI_SETTINGS "$WORK/asked" || fail "opened the settings although it is online"

# An ordinary start: nothing to do, nothing asked.
rm "$WORK/asked"; run early; run late
[[ ! -e "$WORK/asked" ]] || fail "an ordinary start did something"

# A network without a password, on a kiosk.
leave "LENLIN-CLOCK 1" "wifi $(b64 Open)" end
touch "$WORK/online"; run early; run late
grep -qx 'wifi|connect|Open|' "$WORK/asked" && ! grep -q ks_install "$WORK/asked" || fail "open network"

# It cannot join, or was told no network: the person chooses one on the screen.
leave "LENLIN-CLOCK 1" "wifi $(b64 Net) $(b64 wrongpass)" end
run early; run late
grep -q 'am start -a android.settings.WIFI_SETTINGS' "$WORK/asked" && [[ ! -e "$WORK/note" ]] || fail "a wrong password"
leave "LENLIN-CLOCK 1" end
run early; run late
grep -q WIFI_SETTINGS "$WORK/asked" && ! grep -q connect "$WORK/asked" || fail "no network given"

# Half a note, or something else there: left alone.
leave "LENLIN-CLOCK 1" "kiosk 0"
cp "$WORK/misc" "$WORK/before"; run early; run late
[[ ! -s "$WORK/asked" ]] && cmp -s "$WORK/misc" "$WORK/before" || fail "followed half a note"

# The power goes before misc is erased: the next start does it again.
leave "LENLIN-CLOCK 1" "kiosk 0" end
run early; run early
[[ -e "$WORK/note" ]] || fail "a second early run lost the note"
echo "PASS cube-setup"
