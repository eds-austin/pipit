#!/usr/bin/env bash
# Build Pipit's RPMs from the current git commit: pipit (the app), pipit-taxonomy (the
# taxonomy code in taxonomy/, which pipit requires and other apps can use alone) and
# pipit-datapack (the data pack, built locally from your Scythebill checkout; for your own
# machine only).
#   sudo dnf install rpm-build pyproject-rpm-macros python3-devel desktop-file-utils appstream
#   scripts/build-rpm.sh [--rebuild-pack]      -> RPMs under ./dist/rpm/
# The data pack is built once into dist/pack (pipit-build-pack, a few minutes; needs the dev
# environment's shapely) and reused; --rebuild-pack builds it again, e.g. after the
# Scythebill checkout gets a new taxonomy. PIPIT_SCYTHEBILL names another checkout.
# The Python build dependencies are generated from pyproject.toml during the build; if they
# are missing the script says which `dnf builddep` command installs them, then run it again.
set -euo pipefail
cd "$(dirname "$0")/.."

scythebill="${PIPIT_SCYTHEBILL:-$HOME/Projects/scythebill-birdlist}"
if [ "${1:-}" = "--rebuild-pack" ]; then
    rm -rf dist/pack
fi
pack=$(ls dist/pack/pipit-pack-*.sqlite 2>/dev/null | sort -V | tail -1 || true)
if [ -z "$pack" ]; then
    echo "Building the data pack from $scythebill (a few minutes)..." >&2
    mkdir -p dist/pack
    .venv/bin/pipit-build-pack --scythebill "$scythebill" --out dist/pack >/dev/null
    pack=$(ls dist/pack/pipit-pack-*.sqlite | sort -V | tail -1)
fi
pack_file=$(basename "$pack")

version_of() { python3 -c 'import sys, tomllib; print(tomllib.load(open(sys.argv[1], "rb"))["project"]["version"])' "$1"; }
version=$(version_of pyproject.toml)
if [ "$(version_of taxonomy/pyproject.toml)" != "$version" ]; then
    echo "taxonomy/pyproject.toml's version differs from pyproject.toml's ($version):" >&2
    echo "the two are built as one release; give them the same version" >&2
    exit 1
fi
rpmver=${version/.dev/\~dev}      # 0.1.0.dev0 -> 0.1.0~dev0 (sorts before 0.1.0)
# pipit-taxonomy provides this number for the apps built on it (docs/TAXONOMY_INTERFACE.md).
# It is read from the commit being built, and the spec's %check compares it with the built code.
interface=$(git show HEAD:taxonomy/src/pipit_taxonomy/__init__.py |
    sed -n 's/^INTERFACE_VERSION = \([0-9][0-9]*\)$/\1/p')
if [ -z "$interface" ]; then
    echo "no INTERFACE_VERSION = <number> in taxonomy/src/pipit_taxonomy/__init__.py at HEAD" >&2
    exit 1
fi
top="$PWD/dist/rpm"
mkdir -p "$top"/{SOURCES,SPECS}

if ! git diff --quiet HEAD; then
    echo "warning: uncommitted changes are NOT included (the RPM is built from HEAD)" >&2
fi
git archive --format=tar.gz --prefix="pipit-$rpmver/" \
    -o "$top/SOURCES/pipit-$rpmver.tar.gz" HEAD
cp "$pack" "$top/SOURCES/$pack_file"
# Each build gets a newer Release (build time + commit), so `dnf upgrade` installs it over
# the previous build and `rpm -q` shows which commit is installed.
release="1.$(date -u +%Y%m%d.%H%M).g$(git rev-parse --short HEAD)"
sed -e "s/^Version:.*/Version:        $rpmver/" \
    -e "s/^Release:.*/Release:        $release%{?dist}/" \
    packaging/pipit.spec > "$top/SPECS/pipit.spec"

rm -f "$top"/SRPMS/*.buildreqs.nosrc.rpm "$top"/RPMS/noarch/*.rpm "$top"/SRPMS/*.src.rpm
# Installed files get this time as their mtime. Left to rpm it is the %changelog date, the
# same for every build, and Qt's QML disk cache (~/.cache/Pipit) only notices a changed .qml
# file by its mtime, so an upgrade would go on running the previous build's compiled QML.
export SOURCE_DATE_EPOCH="$(git log -1 --format=%ct HEAD)"
set +e
rpmbuild --define "_topdir $top" --define "pack_file $pack_file" \
    --define "taxonomy_interface $interface" -ba "$top/SPECS/pipit.spec"
status=$?
set -e
if [ "$status" -eq 11 ]; then
    # rpmbuild stopped at %generate_buildrequires: dependencies are missing.
    nosrc=$(ls "$top"/SRPMS/*.buildreqs.nosrc.rpm)
    echo >&2
    echo "Missing build dependencies. Install them, then run this script again:" >&2
    echo "    sudo dnf builddep $nosrc" >&2
    exit 11
fi
[ "$status" -eq 0 ] || exit "$status"
echo
echo "RPMs (install all three with: sudo dnf install dist/rpm/RPMS/noarch/pipit-*.rpm):"
ls -1 "$top"/RPMS/noarch/*.rpm "$top"/SRPMS/*.src.rpm
