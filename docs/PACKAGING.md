# Packaging

Pipit installs on Fedora as three RPMs, built on your own machine from one source tree:

| Package | What's in it | Requires |
|---|---|---|
| `pipit` | The app (noarch), on Fedora's own `python3-pyside6`, with its menu entry, icon and AppStream metadata | `pipit-taxonomy`; recommends `pipit-datapack` |
| `pipit-taxonomy` | The taxonomy code (`taxonomy/` in the repository, the `pipit_taxonomy` package): the pack reader and where packs are looked for, the taxon model, the species search, the taxonomy upgrade's mapping core, and `pipit-build-pack` | nothing of Pipit's; suggests `python3-shapely` for `pipit-build-pack` |
| `pipit-datapack` | The data pack: the eBird/Clements and AviList taxonomies, checklists, upgrade mappings, built-in locations and map regions, in `/usr/share/pipit/packs`. About 23 MB (110 MB installed) | nothing |

`pipit-taxonomy` and `pipit-datapack` install without `pipit`, so another app that reads the
data pack can require the first and recommend the second (see
[ADR 0001](adr/0001-taxonomy-code-is-a-distribution-of-its-own.md)). All three share one
version and are built together.

`pipit-taxonomy` also provides `pipit-taxonomy(interface) = 1`: the number of the calls and
fields other apps may rely on ([TAXONOMY_INTERFACE.md](TAXONOMY_INTERFACE.md)). Such an app
is built separately, so it requires that exactly, not the package by name, and `dnf` refuses
an update of Pipit that would break it:

```
Requires:       pipit-taxonomy(interface) = 1
```

The number comes from the code. `scripts/build-rpm.sh` reads `INTERFACE_VERSION` from
`taxonomy/src/pipit_taxonomy/__init__.py` at the commit it builds and passes it to the spec
as `taxonomy_interface`, and `%check` fails if the built package has another. To see it:

```bash
rpm -q --provides pipit-taxonomy          # or rpm -qp --provides on the .rpm file
```

`pipit` itself goes on requiring its own `pipit-taxonomy` at the same version and release.

The data pack is built from your Scythebill checkout. It carries eBird/Clements data, so
`pipit-datapack` is for your own machine: don't publish it without checking the data's
terms. Neither `pipit` nor `pipit-taxonomy` holds taxonomy data.

## Build

```bash
sudo dnf install rpm-build pyproject-rpm-macros python3-devel desktop-file-utils appstream
scripts/build-rpm.sh                 # RPMs in dist/rpm/RPMS/noarch/
```

The script works from the current git commit. Uncommitted changes aren't included, and it
says so. It builds the data pack once into `dist/pack` with `pipit-build-pack` (a few
minutes; it uses the dev environment's `shapely`) and reuses it after that. Run
`scripts/build-rpm.sh --rebuild-pack` when your Scythebill checkout has new taxonomy data.
`PIPIT_SCYTHEBILL` names another checkout.

The Python build dependencies come from `pyproject.toml`, except Pipit's runtime ones, which
the spec lists for `%check` (the generator would ask for `pipit-taxonomy`, which the same
build makes). If any are missing, the build stops and prints the `sudo dnf builddep …`
command that installs them; run it, then the script again.

`%check` runs the core tests of both distributions (`not ui and not scythebill and not
private`): the UI tests need a display and the oracle tests a Scythebill checkout. It also validates the desktop
file and the AppStream metadata. The notes for each version
are in the metadata's `<releases>`.

Each build gets a newer release number (build time and commit), so `dnf upgrade` replaces
the previous one and `rpm -q pipit` shows which commit is installed.

## Build a release for other people

```bash
scripts/build-release.sh             # from the current commit, into dist/release-<version>/
scripts/build-release.sh v0.1.0      # from a tag
```

It needs only `podman`. It builds `pipit` and `pipit-taxonomy` for each supported Fedora
release (`FEDORA="44 45"`) in containers, all at the same time, and adds the release notes
from the metadata's `<releases>` (`packaging/release_notes.py`) and SHA-256 checksums. Each
pair is then installed in a fresh container and Pipit is started once, with a list imported
from `tests/fixtures/bsxm` if this computer has a data pack. The folder appears only when
everything has passed.

The data pack is never in it: the builds get an empty file in its place, and the script
leaves out `pipit-datapack` and the source RPM. Pipit needs a data pack to run, so whoever
installs these packages has to build one with `pipit-build-pack` (see Not yet).

## Install, upgrade, remove

```bash
sudo dnf install dist/rpm/RPMS/noarch/pipit-*.rpm      # all three packages
sudo dnf upgrade dist/rpm/RPMS/noarch/pipit-*.rpm      # after a newer build
sudo dnf remove pipit pipit-taxonomy pipit-datapack
```

Pipit then appears in the Plasma menu (Education, Science). `pipit` starts it from a
terminal, and `pipit List.bsxm` imports a Scythebill list, as does opening a `.bsxm` file
with Pipit. If you once ran `pipit --install-desktop` from a development checkout, run
`.venv/bin/pipit --uninstall-desktop`, so the menu starts the installed Pipit, not the
checkout.

## Data packs

Pipit uses the newest pack version it finds in your own packs folder
(`~/.local/share/pipit/packs`), the system's (`/usr/share/pipit/packs`, from
`pipit-datapack`) and `./datapacks`, in that order on a tie. A pack you build yourself
therefore takes over from the installed one only if it's newer. The lookup is
`pipit_taxonomy.datapack.locate`, so every app that reads the pack picks the same file.

## Not yet

- **Flatpak.** It needs `flatpak-builder`, the KDE runtime, and PySide6 from Qt's PySide
  BaseApp, since the runtime has no PySide6. Deferred for now.
- **A publishable package.** The data pack would have to be built on first run from a
  Scythebill checkout, or its data cleared for redistribution.
