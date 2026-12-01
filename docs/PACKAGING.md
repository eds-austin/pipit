# Packaging

Pipit installs on Fedora as two RPMs, built on your own machine:

| Package | What's in it | Size |
|---|---|---|
| `pipit` | The app (noarch), on Fedora's own `python3-pyside6`, with its menu entry, icon and AppStream metadata | about 2 MB |
| `pipit-datapack` | The data pack: the eBird/Clements and AviList taxonomies, checklists, upgrade mappings, built-in locations and map regions, in `/usr/share/pipit/packs` | about 23 MB (110 MB installed) |

The data pack is built from your Scythebill checkout. It carries eBird/Clements data, so
`pipit-datapack` is for your own machine: don't publish it without checking the data's
terms. The `pipit` package holds no taxonomy data.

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

The Python build dependencies come from `pyproject.toml`. If any are missing, the build
stops and prints the `sudo dnf builddep …` command that installs them; run it, then the
script again.

`%check` runs the core tests (`not ui and not scythebill and not private`): the UI tests
need a display and the oracle tests a Scythebill checkout. It also validates the desktop
file and the AppStream metadata. AppStream still warns about a missing homepage, release
notes and developer, which don't affect installing.

Each build gets a newer release number (build time and commit), so `dnf upgrade` replaces
the previous one and `rpm -q pipit` shows which commit is installed.

## Install, upgrade, remove

```bash
sudo dnf install dist/rpm/RPMS/noarch/pipit-*.rpm      # both packages
sudo dnf upgrade dist/rpm/RPMS/noarch/pipit-*.rpm      # after a newer build
sudo dnf remove pipit pipit-datapack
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
therefore takes over from the installed one only if it's newer.

## Not yet

- **Flatpak.** It needs `flatpak-builder`, the KDE runtime, and PySide6 from Qt's PySide
  BaseApp, since the runtime has no PySide6. It is the next slice of M9.
- **A publishable package.** The data pack would have to be built on first run from a
  Scythebill checkout, or its data cleared for redistribution.
