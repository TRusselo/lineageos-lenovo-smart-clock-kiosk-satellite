#!/usr/bin/env bash
# The pipeline's build job: follow upstream, build, check, and leave the
# image and its commit in $RELEASES/<release>. Writes release.env, whose
# RELEASE is empty when there is nothing new.
set -euo pipefail

cd "$(dirname "$0")/../.."
START="$(pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
echo "RELEASE=" >"$START/release.env"
: >"$START/build-tail.log"

# A clean clone, so the job's own files never count as uncommitted changes.
git clone -q "$START" "$WORK/repo"
cd "$WORK/repo"
git config user.name "$(git -C "$START" config user.name)"
git config user.email "$(git -C "$START" config user.email)"
# Edits made on GitHub itself. Without them the release could not be pushed.
# While the GitHub repository is private there is no way to read it from here.
if GIT_TERMINAL_PROMPT=0 git fetch -q \
  "https://github.com/${GITHUB_REPO:-TRusselo/lineageos-lenovo-smart-display-kiosk-satellite}.git" main 2>/dev/null; then
  git merge -q --no-edit FETCH_HEAD
else
  echo "The GitHub repository cannot be read without a login. Building GitLab's commit."
fi
status=0
scripts/ci/follow-upstream.sh || status=$?
[[ $status -eq 3 ]] && exit 0
[[ $status -eq 0 ]] || exit "$status"

eval "$(sed -n '/^release_version()/,/^}/p' scripts/build.sh)"
release="$(REPO_ROOT=. DEVICE=amber release_version)"
[[ "$release" =~ ^[0-9]{4}\.[0-9]{2}\.[0-9]+$ ]] || { echo "ERROR: odd release: $release" >&2; exit 1; }

make test

# The Echo Plus (2nd gen)'s pipeline builds in the same tree. One at a time,
# and the tree goes back without this device: its files would otherwise be
# part of the Echo's next build.
exec 9>"$ECHO_WORKSPACE/tree.lock"
flock 9
trap '"$WORK/repo/scripts/unstage-tree.sh" "$ECHO_WORKSPACE/lineage-18.1" device/lenovo || true; rm -rf "$WORK"' EXIT
free_gb="$(($(df --output=avail -k "$ECHO_WORKSPACE" | tail -n 1) / 1048576))"
echo "Free on the workspace: $free_gb GB"
((free_gb >= ${MIN_FREE_GB:-60})) || { echo "ERROR: less than ${MIN_FREE_GB:-60} GB free" >&2; exit 1; }

# The tree only needs a sync when upstream moved a pinned project.
pins="$(sha256sum manifest/lock.xml | cut -d' ' -f1)"
if [[ "$(cat "$ECHO_WORKSPACE/synced-lock" 2>/dev/null || true)" != "$pins" ]]; then
  scripts/sync.sh
  echo "$pins" >"$ECHO_WORKSPACE/synced-lock"
fi

if ! IN_CONTAINER=1 CLEAN=1 DEVICE=amber BUILD_MEMORY="${BUILD_MEMORY:-22g}" \
  BUILD_JOBS="${BUILD_JOBS:-8}" BUILD_HIGHMEM_JOBS="${BUILD_HIGHMEM_JOBS:-2}" \
  scripts/build.sh >"$ECHO_WORKSPACE/ci-build-amber.log" 2>&1; then
  tail -n 200 "$ECHO_WORKSPACE/ci-build-amber.log" | tee "$START/build-tail.log"
  exit 1
fi
tail -n 20 "$ECHO_WORKSPACE/ci-build-amber.log" | tee "$START/build-tail.log"
DEVICE=amber scripts/check-image.sh

out="$RELEASES/amber/$release"
name="lineageos-lenovo-smart-display-kiosk-satellite-$release-amber.zip"
rm -rf "$out"
mkdir -p "$out"
scripts/pack-amber-update.py \
  "$(ls -t "$ECHO_WORKSPACE"/lineage-18.1/out/target/product/amber/lineage_amber-img-*.zip | head -n 1)" "$release" \
  "$ECHO_WORKSPACE/lineage-18.1/out/target/product/amber/system/build.prop" "$out/$name"
(cd "$out" && sha256sum "$name" >"$name.sha256")
git bundle create -q "$out/repo.bundle" HEAD
python3 scripts/ci/next-release.py notes >"$out/notes.md"
echo "RELEASE=$release" >"$START/release.env"
echo "Built $release"
