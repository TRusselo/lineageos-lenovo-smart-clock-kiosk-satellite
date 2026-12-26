#!/usr/bin/env bash
# Generate vendor/lenovo/amber in the tree, which the Lenovo Smart Display 8's
# image takes everything it does not build from:
#
#  - The graphics driver, firmware and boot control library blobs/amber/files.txt
#    names, and the amplifier's settings, from Lenovo's own firmware
#    (blobs/amber/firmware.txt). It is downloaded once, about 740 MB.
#  - Widevine, which blobs/amber/widevine.txt names, from LineageOS's files of
#    another device.
#  - The kernel and its headers, the package blobs/amber/kernel.txt names
#    (kernel/amber/README.md).
#  - The recovery, made from the Echo Show 8's TWRP (scripts/make-amber-recovery.py).
#
# Every file is checked against its sha256. None of these files are in this
# repository.
#
# usage: scripts/extract-amber-blobs.sh
#
# The kernel package and TWRP are taken from the workspace (downloads/amber/)
# when they are there, otherwise from this project's package registry, in a CI
# job.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WORKSPACE_DIR="${ECHO_WORKSPACE:-$REPO_ROOT/workspace}"
TREE="${LINEAGE_TREE:-$WORKSPACE_DIR/lineage-18.1}"
OUT="$TREE/vendor/lenovo/amber"
STOCK="$WORKSPACE_DIR/extracted/amber-oimk-211005"
DOWNLOADS="$WORKSPACE_DIR/downloads/amber"
PARTITIONS=(system_a vendor_a oem_a)
SPARROW=app/com.google.android.things.sparrow.oem/app.apk

die() { echo "ERROR: $*" >&2; exit 1; }
sum() { sha256sum "$1" | awk '{print $1}'; }
pin() { awk -v key="$1" '$1 == key {print $2}' "$REPO_ROOT/blobs/amber/firmware.txt"; }
matches() { [[ -f "$1" && "$(sum "$1")" == "$2" ]]; }

[[ $# -eq 0 ]] || { echo "usage: $0" >&2; exit 2; }
[[ -d "$TREE/build" ]] || die "LineageOS 18.1 not synced at $TREE"
for tool in 7z curl python3 rsync sha256sum tar; do
  command -v "$tool" >/dev/null || die "required tool not found: $tool"
done

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$STOCK" "$DOWNLOADS" "$TMP/proprietary" "$TMP/kernel"

# Lenovo's partitions. They stay in the workspace, the archive does not.
complete=1
for partition in "${PARTITIONS[@]}"; do
  matches "$STOCK/$partition.img" "$(pin "$partition")" || complete=0
done
if [[ $complete == 0 ]]; then
  archive="$DOWNLOADS/firmware.7z"
  if ! matches "$archive" "$(pin archive)"; then
    curl -fsSL --retry 3 -o "$archive.part" "$(pin url)"
    matches "$archive.part" "$(pin archive)" || die "sha256 mismatch: Lenovo's firmware"
    mv "$archive.part" "$archive"
  fi
  # 7z ends with an error once the last partition is out and nobody reads on.
  { 7z x -so "$archive" 2>/dev/null || true; } |
    python3 "$REPO_ROOT/scripts/extract-amber-stock.py" "$STOCK" "${PARTITIONS[@]}"
  for partition in "${PARTITIONS[@]}"; do
    matches "$STOCK/$partition.img" "$(pin "$partition")" || die "sha256 mismatch: $partition"
  done
  rm -f "$archive"
fi

unpack() {
  7z x -y -o"$TMP/$1" "$STOCK/$1.img" "$2" >"$TMP/7z.log" 2>&1 || true
  [[ -f "$TMP/$1/$2" ]] || { tail -n 20 "$TMP/7z.log" >&2; die "$2 is not in Lenovo's $1"; }
}

copy_files=()
while IFS=: read -r partition source destination expected_sha expected_size; do
  [[ -z "$partition" || "$partition" == \#* ]] && continue
  [[ "$destination" != /* && "$destination" != *".."* ]] || die "unsafe destination: $destination"
  unpack "$partition" "$source"
  file="$TMP/$partition/$source"
  [[ "$(stat -c %s "$file")" == "$expected_size" ]] || die "wrong size: $source"
  [[ "$(sum "$file")" == "$expected_sha" ]] || die "sha256 mismatch: $source"
  install -D -m 0644 "$file" "$TMP/proprietary/$destination"
  copy_files+=("$destination")
done <"$REPO_ROOT/blobs/amber/files.txt"

# Widevine.
url="$(awk '$1 == "url" {print $2}' "$REPO_ROOT/blobs/amber/widevine.txt")"
while IFS=: read -r source destination expected_sha expected_size; do
  [[ -z "$source" || "$source" == \#* || "$source" == url\ * ]] && continue
  [[ "$destination" != /* && "$destination" != *".."* ]] || die "unsafe destination: $destination"
  file="$DOWNLOADS/widevine-$(basename "$destination")"
  if ! matches "$file" "$expected_sha"; then
    curl -fsSL --retry 3 -o "$file.part" "$url/$source"
    [[ "$(stat -c %s "$file.part")" == "$expected_size" ]] || die "wrong size: $source"
    matches "$file.part" "$expected_sha" || die "sha256 mismatch: $source"
    mv "$file.part" "$file"
  fi
  install -D -m 0644 "$file" "$TMP/proprietary/$destination"
  copy_files+=("$destination")
done <"$REPO_ROOT/blobs/amber/widevine.txt"

# The amplifier's settings are a table inside Lenovo's hardware app.
unpack oem_a "$SPARROW"
[[ "$(sum "$TMP/oem_a/$SPARROW")" == "$(pin app)" ]] || die "sha256 mismatch: $SPARROW"
mkdir -p "$TMP/proprietary/etc"
python3 "$REPO_ROOT/scripts/extract-amber-amp.py" "$TMP/oem_a/$SPARROW" "$TMP/proprietary/etc/amber-amp.bin"
[[ "$(sum "$TMP/proprietary/etc/amber-amp.bin")" == "$(pin amp)" ]] || die "sha256 mismatch: the amplifier's settings"
copy_files+=(etc/amber-amp.bin)

# A file of this project's package registry, kept in the workspace.
fetch() {
  local file="$1" path="$2" expected_sha="$3"
  matches "$DOWNLOADS/$file" "$expected_sha" && return
  [[ -n "${CI_JOB_TOKEN:-}" ]] || die "$file is not there. Put it in $DOWNLOADS ($4)."
  curl -fsSL --retry 3 -o "$DOWNLOADS/$file.part" -H @<(printf 'JOB-TOKEN: %s' "$CI_JOB_TOKEN") \
    "$CI_API_V4_URL/projects/$CI_PROJECT_ID/packages/generic/$path/$file"
  matches "$DOWNLOADS/$file.part" "$expected_sha" || die "sha256 mismatch: $file"
  mv "$DOWNLOADS/$file.part" "$DOWNLOADS/$file"
}

# The kernel package.
read -r version package expected_sha < <(grep -v '^#' "$REPO_ROOT/blobs/amber/kernel.txt")
fetch "$package" "amber-kernel/$version" "$expected_sha" kernel/amber/README.md
tar -xzf "$DOWNLOADS/$package" -C "$TMP/kernel" --strip-components=1
[[ -f "$TMP/kernel/zImage-dtb" && -d "$TMP/kernel/include/linux" ]] || die "$package is not whole"
cp "$REPO_ROOT/kernel/amber/headers.mk" "$TMP/kernel/Makefile"

# The recovery, which the boot image carries beside the kernel.
fetch twrp-crown-2.0.1.img amber-recovery/1 "$(pin twrp)" blobs/amber/firmware.txt
python3 "$REPO_ROOT/scripts/make-amber-recovery.py" "$DOWNLOADS/twrp-crown-2.0.1.img" \
  "$TMP/kernel/zImage-dtb" "$TMP/recovery-ramdisk.gz"

{
  echo "# Generated by scripts/extract-amber-blobs.sh. Do not edit."
  echo
  echo "PRODUCT_COPY_FILES += \\"
  last=$((${#copy_files[@]} - 1))
  for i in "${!copy_files[@]}"; do
    line="    vendor/lenovo/amber/proprietary/${copy_files[$i]}:\$(TARGET_COPY_OUT_VENDOR)/${copy_files[$i]}"
    if ((i < last)); then echo "$line \\"; else echo "$line"; fi
  done
} >"$TMP/amber-vendor.mk"

mkdir -p "$OUT/kernel-headers"
rsync -a --delete --checksum "$TMP/proprietary/" "$OUT/proprietary/"
rsync -a --delete --checksum "$TMP/kernel/include" "$TMP/kernel/Makefile" "$OUT/kernel-headers/"
rsync --checksum "$TMP/amber-vendor.mk" "$TMP/kernel/zImage-dtb" "$TMP/recovery-ramdisk.gz" "$OUT/"
echo "Extracted ${#copy_files[@]} Lenovo Smart Display 8 files, its kernel and its recovery to $OUT."
