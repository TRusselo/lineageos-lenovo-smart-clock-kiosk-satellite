#!/usr/bin/env bash
# Kiosk Satellite's first start after ks-install put it in. On a GPU that
# Flutter's Impeller does not work with, it dies before its first picture, and
# only after a few such starts turns to Skia. Android stops starting it before
# that, so ks-install has to. The commands of Android are stand-ins.
set -euo pipefail
cd "$(dirname "$0")/.."
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }
mkdir "$WORK/bin"
for name in pm cmd appops dumpsys dpm settings setprop getprop log; do printf '#!/bin/sh\n' >"$WORK/bin/$name"; done
cat >"$WORK/bin/pm" <<S
#!/bin/sh
case "\$1" in path) [ -e "$WORK/installed" ] ;; install) touch "$WORK/installed" ;; esac
S
cat >"$WORK/bin/curl" <<S
#!/bin/sh
echo '"browser_download_url": "https://example.com/kiosk-satellite-1.2.3.apk"'
S
# Each start is a new process, and the first \$dies of them do not last a sleep.
cat >"$WORK/bin/am" <<S
#!/bin/sh
echo "\$*" >>"$WORK/starts"
n=\$(wc -l <"$WORK/starts")
echo \$((100 + n)) >"$WORK/pid"
S
cat >"$WORK/bin/sleep" <<S
#!/bin/sh
n=\$(cat "$WORK/starts" 2>/dev/null | wc -l)
[ "\$n" -gt "\$(cat "$WORK/dies")" ] || rm -f "$WORK/pid"
S
printf '#!/bin/sh\ncat "%s/pid" 2>/dev/null\n' "$WORK" >"$WORK/bin/pidof"
chmod +x "$WORK"/bin/*
sed -e "s#/system/bin/log#$WORK/bin/log#; s#^APK=.*#APK=$WORK/ks.apk#" common/init/ks-install.sh >"$WORK/ks-install"
run() { echo "$1" >"$WORK/dies"; rm -f "$WORK"/{starts,pid}; PATH="$WORK/bin:$PATH" timeout 20 sh "$WORK/ks-install" >/dev/null; }
starts() { [[ -e "$WORK/starts" ]] && wc -l <"$WORK/starts" || echo 0; }

run 0
[[ "$(starts)" == 1 ]] || fail "started $(starts) times although the first one ran"
grep -q 'ProvisionActivity' "$WORK/starts" || fail "the first start is not the provisioning one"

rm "$WORK/installed"; run 3
[[ "$(starts)" == 4 ]] || fail "died three times, started $(starts) times"

rm "$WORK/installed"; run 99
(( $(starts) <= 6 )) || fail "never stops starting it"

# Already installed: Android starts it, being the home screen.
run 0
[[ "$(starts)" == 0 ]] || fail "started it on an ordinary boot"
echo "PASS ks-install"
