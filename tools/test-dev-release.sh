#!/usr/bin/env bash
# Exercise the release transaction only against a disposable local Git remote.
set -euo pipefail
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir "$tmp/project"
for file in package.blood blood/*/package.blood tools/dev-release.sh src/version.blood web/public/index.html; do
    [[ -f $file ]] || continue
    mkdir -p "$tmp/project/$(dirname "$file")"
    cp "$file" "$tmp/project/$file"
done
cd "$tmp/project"
git init -q -b main
git config user.name test
git config user.email test@example.invalid
git init -q --bare -b main "$tmp/remote"
git remote add origin "$tmp/remote"
release() { bash tools/dev-release.sh "$@"; }
reject() { if "$@" >"$tmp/output" 2>&1; then echo "Expected failure: $*" >&2; exit 1; fi; }
commit() { git add .; git commit -qm "$1"; git push -q origin main; GITHUB_SHA=$(git rev-parse HEAD); }

initial=$(release current)
# Use the real manifest layout with a controlled prerelease and build metadata.
for file in package.blood blood/*/package.blood src/version.blood web/public/index.html; do
    [[ -f $file ]] || continue
    awk -v v="$initial" '{ i=index($0,v); if(i) $0=substr($0,1,i-1) "1.23.99-beta.1+local" substr($0,i+length(v)); print }' "$file" > "$tmp/input"
    cat "$tmp/input" > "$file"
done
unset DEPENDENCY_PATCH
echo before > tools/blood.sha256
export GITHUB_SHA GITHUB_EVENT_NAME=push GITHUB_REF=refs/heads/main
commit base
base=$GITHUB_SHA
[[ $(release prepare) == 1.23.100-dev && $(release current) == 1.23.100-dev ]]
tested=$(git write-tree)
git restore --source=HEAD --staged --worktree .
for mirror in src/version.blood web/public/index.html; do
    [[ -f $mirror ]] || continue
    sed 's/1\.23\.99-beta\.1+local/1.23.99-beta.1+local.extra/' "$mirror" > "$tmp/stale"
    cp "$tmp/stale" "$mirror"
    reject release current
    git restore -- "$mirror"
done
GITHUB_EVENT_NAME=pull_request reject release publish
GITHUB_REF=refs/heads/topic reject release publish
GITHUB_SHA=wrong reject release publish
release publish
[[ $(git rev-parse 'HEAD^{tree}') == "$tested" ]]
[[ $(git --git-dir="$tmp/remote" rev-parse main) == "$(git rev-parse HEAD)" ]]
[[ $(git --git-dir="$tmp/remote" rev-parse 'v1.23.100-dev^{}') == "$(git rev-parse HEAD)" ]]
[[ $(git cat-file -t v1.23.100-dev) == tag ]]
GITHUB_SHA=$(git rev-parse HEAD)
release publish
# A stale CI retry must not bump the newer tip.
git switch -q --detach "$base"
GITHUB_SHA="$base" release publish
git switch -q main
[[ $(git rev-parse HEAD) == "$GITHUB_SHA" && $(git tag | wc -l) == 1 ]]

echo work > work
commit change
# Simulate a rewind during the version commit, after the build's tip check.
(
    git clone -q "$tmp/remote" "$tmp/race"
    cd "$tmp/race"
    cat >.git/hooks/post-commit <<'HOOK'
#!/bin/sh
git --git-dir=../remote update-ref refs/heads/main HEAD~2
HOOK
    chmod +x .git/hooks/post-commit
    reject release publish
)
[[ $(git --git-dir="$tmp/remote" rev-parse main) == "$base" ]]
git push -q origin main

# A remote-only conflicting tag must reject both updates.
git --git-dir="$tmp/remote" tag v1.23.101-dev "$base"
reject release publish
[[ $(git --git-dir="$tmp/remote" rev-parse main) == "$GITHUB_SHA" ]]
[[ $(git --git-dir="$tmp/remote" rev-parse v1.23.101-dev) == "$base" ]]

# Start at a tagged commit. Only the exact tested patch can advance main.
git --git-dir="$tmp/remote" tag -d v1.23.101-dev
git clone -q "$tmp/remote" "$tmp/updates"
cd "$tmp/updates"
release publish
GITHUB_SHA=$(git rev-parse HEAD)
echo after > tools/blood.sha256
delta=$(git diff | base64 | tr -d '\n')
git restore -- tools/blood.sha256
echo '# unexpected' >> tools/dev-release.sh
bad=$(git diff | base64 | tr -d '\n')
git restore -- tools/dev-release.sh
GITHUB_EVENT_NAME=schedule reject release publish
DEPENDENCY_PATCH=$delta reject release publish
DEPENDENCY_PATCH=$bad reject release prepare
git restore --source=HEAD --staged --worktree .
DEPENDENCY_PATCH=$delta release prepare
tested=$(git write-tree)
git restore --source=HEAD --staged --worktree .
GITHUB_EVENT_NAME=schedule DEPENDENCY_PATCH=$delta release publish
[[ $(git rev-parse 'HEAD^{tree}') == "$tested" && $(cat tools/blood.sha256) == after ]]

manifest=package.blood
if [[ ! -f $manifest ]]; then manifest=blood/cli/package.blood; fi
for v in 1.2 01.2.3 1.2.03 1.2.3-01 1.2.3- 1.2.3+bad..id; do
    printf 'Package {\n    version: "%s"\n}\n' "$v" > "$manifest"
    reject release current
done
echo "Development release checks passed (source $initial)"
