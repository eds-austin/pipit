#!/usr/bin/env bash
# Build the packages of a release that can be given to other people, and start each once:
#   scripts/build-release.sh                -> dist/release-<version>/, from the current commit
#   scripts/build-release.sh v0.1.0         -> from a tag or any other commit
#   scripts/build-release.sh --out DIR ...  -> somewhere else
# The folder gets the pipit and pipit-taxonomy RPMs for each Fedora release (FEDORA="44 45"),
# RELEASE-NOTES.md and SHA256SUMS. It appears only when every build and check has passed.
# It never holds the data pack (eBird/Clements data): the builds get an empty file in its
# place. For your own machine, with the data pack, use scripts/build-rpm.sh.
# Needs podman. Each build works on its own fresh clone, so uncommitted changes are never
# included, and they all run at the same time.
set -euo pipefail
cd "$(dirname "$0")/.."

fedoras=${FEDORA:-44 45}
ref=HEAD
out=
while [[ $# -gt 0 ]]; do
    case $1 in
        --out) out=$(realpath -m "${2:?--out needs a folder}"); shift 2 ;;
        -*) sed -n '2,/^set /{/^#/s/^# \?//p}' "$0"; exit 2 ;;
        *) ref=$1; shift ;;
    esac
done
for tool in git podman python3; do
    command -v "$tool" >/dev/null || { echo "error: $tool is not installed" >&2; exit 1; }
done

commit=$(git rev-parse --verify "$ref^{commit}")
mkdir -p dist
work=$(mktemp -d "$PWD/dist/release-build.XXXXXX")
trap 'trap - INT TERM; echo "stopped; unfinished files are in $work" >&2; kill 0' INT TERM
refuse() { echo "error: $1" >&2; rm -rf "$work"; exit 1; }

# No hard links: podman relabels the files it mounts, and must not touch this repo's.
clone() {
    git clone --quiet --no-hardlinks --no-checkout . "$work/$1"
    git -C "$work/$1" checkout --quiet --detach "$commit"
}

clone notes
version=$(python3 -c 'import sys, tomllib; print(tomllib.load(open(sys.argv[1], "rb"))["project"]["version"])' \
    "$work/notes/pyproject.toml")
out=${out:-$PWD/dist/release-$version}
[[ ! -e $out ]] || refuse "$out already exists. Move it away first, or choose another folder with --out."
mkdir "$work/release"
python3 "$work/notes/packaging/release_notes.py" "$version" > "$work/release/RELEASE-NOTES.md" ||
    refuse "no release notes for $version"

echo "Pipit $version, commit ${commit:0:7}"
if [[ $(git rev-parse --quiet --verify "refs/tags/v$version^{commit}") != "$commit" ]]; then
    echo "warning: this commit is not tagged v$version, so this is a test build" >&2
fi
if [[ $ref == HEAD ]] && ! git diff --quiet HEAD; then
    echo "warning: uncommitted changes are NOT included" >&2
fi

# The newest data pack on this computer, only to start the finished packages with.
pack=$({ find dist/pack datapacks -maxdepth 1 -name 'pipit-pack-*.sqlite' -printf '%f\t%p\n' 2>/dev/null || true; } |
    sort -V | tail -n 1 | cut -f 2)
[[ -n $pack ]] || echo "warning: no data pack in dist/pack or datapacks, so Pipit is only started without a list" >&2

build_rpm() {
    local src=$work/fc$1 check=$work/check-fc$1 image=registry.fedoraproject.org/fedora:$1
    mkdir -p "$src/dist/pack" "$check"
    : > "$src/dist/pack/pipit-pack-0.0.sqlite"      # the empty stand-in for the data pack
    podman run --rm --init -v "$src:/src:Z" -w /src "$image" \
        bash -euo pipefail -c '
            dnf install -y git rpm-build pyproject-rpm-macros python3-devel dnf-plugins-core
            git config --global --add safe.directory /src
            dnf builddep -y --define "taxonomy_interface 0" packaging/pipit.spec
            # The build asks for its Python dependencies in rounds: 11 means "install these".
            for attempt in 1 2 3 4 5; do
                status=0; scripts/build-rpm.sh || status=$?
                [ "$status" -eq 11 ] || break
                dnf builddep -y dist/rpm/SRPMS/*.buildreqs.nosrc.rpm
            done
            exit "$status"
        '
    cp "$src"/dist/rpm/RPMS/noarch/pipit-[0-9]*.rpm "$src"/dist/rpm/RPMS/noarch/pipit-taxonomy-*.rpm "$check/"

    # Install them in a fresh container, so a missing requirement shows, and start Pipit.
    cp "$src/tests/fixtures/bsxm/trips.bsxm" "$check/"
    [[ -z $pack ]] || cp --reflink=auto "$pack" "$check/"
    podman run --rm --init -v "$check:/check:Z" -w /check -e QT_QPA_PLATFORM=offscreen "$image" \
        bash -euo pipefail -c '
            if rpm -qlp ./*.rpm | grep "\.sqlite"; then
                echo "error: the packages hold a data pack" >&2; exit 1
            fi
            dnf install -y ./*.rpm
            pack=$(ls pipit-pack-*.sqlite 2>/dev/null || true)
            if [ -n "$pack" ]; then
                pipit-list --pack "$pack" import trips.bsxm trips.pipit
                timeout 120 pipit --smoke-test --pack "$pack" --list trips.pipit
            else
                timeout 120 pipit --smoke-test
            fi
        '
}

names=()
pids=()
for fedora in $fedoras; do
    clone "fc$fedora"
    build_rpm "$fedora" > "$work/fc$fedora.log" 2>&1 < /dev/null &
    names+=("fc$fedora")
    pids+=("$!")
done
echo "building: ${names[*]}"
echo "logs: $work/*.log"

failed=0
for i in "${!pids[@]}"; do
    if wait "${pids[$i]}"; then
        echo "ok      ${names[$i]}"
    else
        failed=1
        echo "FAILED  ${names[$i]}; the end of its log:"
        tail -n 20 "$work/${names[$i]}.log" | sed 's/^/    /'
    fi
done
if [[ $failed -ne 0 ]]; then
    echo "error: no release folder written. The full logs are in $work" >&2
    exit 1
fi

for fedora in $fedoras; do cp "$work/check-fc$fedora"/*.rpm "$work/release/"; done
(cd "$work/release" && sha256sum -- *.rpm > SHA256SUMS)
mkdir -p "$(dirname "$out")"
mv "$work/release" "$out"
rm -rf "$work"
echo
echo "Release files in $out:"
cat "$out/SHA256SUMS"
