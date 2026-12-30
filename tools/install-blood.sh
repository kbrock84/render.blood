#!/usr/bin/env bash
# This installer runs on Linux CI hosts only.
set -euo pipefail
cd "$(dirname "$0")/.."
arch=$(uname -m)
if [[ $arch == aarch64 ]]; then arch=arm64; fi
archive=$(awk -v suffix="-linux-$arch.tar.gz" '$2 ~ (suffix "$") {print $2}' tools/blood.sha256)
[[ $archive =~ ^blood-([0-9]+\.[0-9]+\.[0-9]+)-linux-(x86_64|arm64)\.tar\.gz$ ]] || exit 1
version=${BASH_REMATCH[1]}
dir=$(mktemp -d "${RUNNER_TEMP:-/tmp}/blood.XXXXXXXX")
cp tools/blood.sha256 "$dir"
cd "$dir"
curl -fsSL --retry 3 "https://github.com/anomalyco/blood/releases/download/v$version/$archive" -o "$archive"
sha256sum --check --ignore-missing blood.sha256 >&2
tar -xzf "$archive"
if [[ -n ${GITHUB_PATH:-} ]]; then echo "$dir" >> "$GITHUB_PATH"; fi
echo "$dir"
