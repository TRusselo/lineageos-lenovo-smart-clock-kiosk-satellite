#!/usr/bin/env bash
# The pipeline's publish job: sign the checked image, push its commit to
# GitLab and GitHub and publish the release. It only runs scripts from the
# commit the pipeline started on, not from the merge it publishes.
set -euo pipefail

cd "$(dirname "$0")/../.."
[[ -n "${RELEASE:-}" ]] || { echo "Nothing new to publish."; exit 0; }
[[ -n "${GITHUB_TOKEN:-}" ]] || { echo "ERROR: no GITHUB_TOKEN" >&2; exit 1; }
GITHUB_REPO="${GITHUB_REPO:-TRusselo/lineageos-lenovo-smart-clock-kiosk-satellite}"
export GITHUB_REPO
out="$RELEASES/cube/$RELEASE"
name="lineageos-lenovo-smart-clock-kiosk-satellite-$RELEASE-cube.zip"
(cd "$out" && sha256sum -c "$name.sha256")
LIDAR_OTA_KEY="${LIDAR_OTA_KEY:-/keys/release-key.pem}" scripts/sign-release.sh "$out/$name"
python3 scripts/list-cube-update.py "$out/$name" "$GITHUB_REPO" >"$out/updates.json"

git fetch -q "$out/repo.bundle" HEAD
commit="$(git rev-parse FETCH_HEAD)"
# Tokens go through the environment, never into a URL or a log.
push() {
  GIT_USER="$2" GIT_PASS="$3" git -c credential.helper= \
    -c credential.helper='!f() { echo "username=$GIT_USER"; echo "password=$GIT_PASS"; }; f' \
    push "$1" "$commit:refs/heads/main" "$commit:refs/tags/cube-$RELEASE"
}
push "$CI_PROJECT_URL.git" gitlab-ci-token "$CI_JOB_TOKEN"
push "https://github.com/$GITHUB_REPO.git" x-access-token "$GITHUB_TOKEN"

{
  cat "$out/notes.md"
  printf '\n### Updating\n\nInstall it from the clock'"'"'s **Firmware** entity in Home Assistant or from Kiosk Satellite'"'"'s remote admin. A clock with 2026.12.8-r1 needs `lenlin-clock` once more. For a first install, see the [README](https://github.com/%s#readme).\n\nSHA-256: `%s`\n' \
    "$GITHUB_REPO" "$(cut -d' ' -f1 "$out/$name.sha256")"
} | python3 scripts/ci/publish.py "$RELEASE" "$out/$name"
