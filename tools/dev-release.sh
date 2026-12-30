#!/usr/bin/env bash
# The manifests are authoritative. Test and publish start from the same clean SHA.
set -euo pipefail
export LC_ALL=C
files=(package.blood)

die() { echo "dev-release: $*" >&2; exit 1; }
version() {
    sed -n -e 's/^[[:space:]]*version: "\([^"]*\)"[[:space:]]*$/\1/p' "$1"
}

# Strict SemVer, including numeric prerelease identifiers without leading zeros.
number='(0|[1-9][0-9]*)'
pre="($number|[0-9A-Za-z-]*[A-Za-z-][0-9A-Za-z-]*)"
build='[0-9A-Za-z-]+'
semver="^$number\.$number\.$number(-$pre(\.$pre)*)?(\+$build(\.$build)*)?$"
current=$(version "${files[0]}")
[[ $current =~ $semver ]] || die "expected one SemVer version in ${files[0]}"
patch=${BASH_REMATCH[3]}
prefix="${BASH_REMATCH[1]}.${BASH_REMATCH[2]}"
# Increment decimal digits without overflowing shell arithmetic.
carry=1
digits=
while [[ -n $patch ]]; do
    n=$(( ${patch: -1} + carry ))
    digits="$((n % 10))$digits"
    carry=$((n / 10))
    patch=${patch%?}
done
if [[ $carry == 1 ]]; then digits="1$digits"; fi
next="$prefix.$digits-dev"

for file in "${files[@]}"; do
    [[ $(version "$file") == "$current" ]] || die "inconsistent version in $file"
done
case ${1:-} in
    current) echo "$current"; exit 0 ;;
    prepare) ;;
    publish)
        [[ ${GITHUB_REF:-} == refs/heads/main ]] || die "only main can publish"
        case ${GITHUB_EVENT_NAME:-} in
            push) [[ -z ${DEPENDENCY_PATCH:-} ]] || die "unexpected patch on push" ;;
            schedule|workflow_dispatch) [[ -n ${DEPENDENCY_PATCH:-} ]] || die "no updates" ;;
            *) die "unexpected event" ;;
        esac
        [[ $(git rev-parse HEAD) == "${GITHUB_SHA:-}" ]] || die "checkout does not match the tested commit"
        tip=$(git ls-remote --exit-code origin refs/heads/main)
        if [[ ${tip%%[[:space:]]*} != "$GITHUB_SHA" ]]; then
            echo "Skipping superseded build $GITHUB_SHA"
            exit 0
        fi
        if [[ -z ${DEPENDENCY_PATCH:-} ]] && git tag --points-at HEAD | grep -Fxq "v$current"; then
            echo "Already tagged v$current"
            exit 0
        fi
        ;;
    *) die 'use current, prepare or publish' ;;
esac

git diff --quiet HEAD -- "${files[@]}" || die "version files must start clean"
git diff --cached --quiet || die "index must start clean"
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
for file in "${files[@]}"; do
    # Exact string matching avoids interpreting SemVer dots and '+' as patterns.
    awk -v old="$current" -v new="$next" '
        /^[[:space:]]*version: "/ {
            i = index($0, old)
            if (i) { ++found; $0 = substr($0,1,i-1) new substr($0,i+length(old)) }
        }
        { print }
        END { if (found != 1) exit 1 }' "$file" > "$tmp" || die "expected exactly one version line in $file"
    cat "$tmp" > "$file"
done
git add -- "${files[@]}"
if [[ -n ${DEPENDENCY_PATCH:-} ]]; then
    # The resolver only supplies tracked data. Never run fetched code in the writer.
    before=$(git write-tree)
    printf '%s' "$DEPENDENCY_PATCH" | base64 -d | git apply --index
    [[ $(git write-tree) != "$before" ]] || die "empty patch"
    [[ -z $(git diff --cached --summary "$before") ]] || die "unexpected file or mode change"
    while IFS= read -r path; do
        case "$path" in
            tools/blood.sha256|package.blood|package.lock|workspace.blood) ;;
            *) die "unexpected dependency path: $path" ;;
        esac
    done < <(git diff --cached --name-only "$before")
    [[ $(bash "$0" current) == "$next" ]] || die "patch changed the release version"
fi
if [[ $1 == prepare ]]; then echo "$next"; exit 0; fi

export GIT_AUTHOR_NAME='github-actions[bot]'
export GIT_AUTHOR_EMAIL='41898282+github-actions[bot]@users.noreply.github.com'
export GIT_COMMITTER_NAME="$GIT_AUTHOR_NAME" GIT_COMMITTER_EMAIL="$GIT_AUTHOR_EMAIL"
git commit -m "chore: bump development version to $next"
git tag -a "v$next" -m "Development build v$next"
# Only append a direct child. The exact lease also rejects a rewind or
# deletion after the tip check. The annotated tag is never overwritten.
[[ $(git rev-parse HEAD^) == "$GITHUB_SHA" ]] || die "unexpected release parent"
git push --atomic --force-with-lease="refs/heads/main:$GITHUB_SHA" \
    origin HEAD:refs/heads/main "refs/tags/v$next"
