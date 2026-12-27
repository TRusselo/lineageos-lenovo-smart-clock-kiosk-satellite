#!/usr/bin/env bash
# The clock's Bluetooth address: made from the Wi-Fi one, and the same at
# every start.
set -euo pipefail
cd "$(dirname "$0")/.."
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }
sed -e "s#^out=.*#out=$WORK/out#; s#^net=.*#net=$WORK/net#; s#sleep 0.5#:#; s#^chown.*##" \
  sources/device/lenovo/cube/init/cube-btmac.sh >"$WORK/btmac"

echo 10:20:30:aa:bb:cc >"$WORK/net"
sh "$WORK/btmac"
[[ "$(cat "$WORK/out")" == 12:20:30:aa:bb:cc ]] || fail "made $(cat "$WORK/out")"

# Without Wi-Fi it keeps the address, or makes one up that is not multicast.
rm "$WORK/net"
sh "$WORK/btmac"
[[ "$(cat "$WORK/out")" == 12:20:30:aa:bb:cc ]] || fail "changed the address"
rm "$WORK/out"
sh "$WORK/btmac"
[[ "$(cat "$WORK/out")" =~ ^[0-9a-f][26ae](:[0-9a-f]{2}){5}$ ]] || fail "made up $(cat "$WORK/out")"
echo "PASS cube-btmac"
