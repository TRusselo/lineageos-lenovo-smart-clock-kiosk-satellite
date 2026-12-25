#!/usr/bin/env bash
# Take a source tree of our own out of the shared LineageOS tree, and forget
# what is staged, so the next stage-tree.sh of any device starts over.
#
# usage: scripts/unstage-tree.sh <LineageOS tree> <path in it>
set -euo pipefail

[[ $# -eq 2 && -d "$1/build" && "$2" == device/?* && "$2" != *..* ]] || {
  echo "usage: $0 <LineageOS tree> <device/... path in it>" >&2
  exit 2
}
rm -f "$1/.repo/kiosk-satellite-state/patches.sha256"
rm -rf "${1:?}/$2"
