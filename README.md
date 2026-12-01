# Pipit

*Bird Listing.*

A modern, keyboard-first bird list app for Linux desktops, compatible with Scythebill .bsxm files.

See [docs/PLAN.md](docs/PLAN.md) and [docs/BUILD_PROMPT.md](docs/BUILD_PROMPT.md).

## Install on Fedora

```bash
scripts/build-rpm.sh                                   # the app and a data pack from your Scythebill checkout
sudo dnf install dist/rpm/RPMS/noarch/pipit-*.rpm      # then start Pipit from the Plasma menu
```

See [docs/PACKAGING.md](docs/PACKAGING.md).

## Run it from a checkout

```bash
python3 -m venv --system-site-packages .venv
.venv/bin/pip install -e '.[packbuild]' pytest ruff mypy
.venv/bin/pipit-build-pack         # build the taxonomy data pack from a Scythebill checkout
.venv/bin/pipit-list import List.bsxm List.pipit   # a Scythebill list into Pipit
.venv/bin/pipit-list export List.pipit Copy.bsxm   # and back, exactly as Scythebill writes it
.venv/bin/pipit --list List.pipit  # opens maximized; Ctrl+2 enters sightings, F1 shows every key
.venv/bin/pipit --install-desktop  # add Pipit to the Plasma menu for this user
scripts/ci.sh                      # lint, types and tests
```

Status: milestones M0 to M8 are done: the app shell, the data pack and search, lists (.bsxm import and export, storage, undo, backups), entering sightings, browsing species, locations and trips, queries and reports (with eBird and CSV import and export), the special reports and maps, and taxonomy upgrades and your list's own taxonomies (M8). M9 is in progress: RPMs for Fedora are built (see docs/PACKAGING.md); a Flatpak comes next. See [docs/PLAN.md](docs/PLAN.md) and the other guides in [docs/](docs/).
