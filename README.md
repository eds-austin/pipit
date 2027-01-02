# Pipit

*Bird Listing.*

A modern, keyboard-first bird list app for Linux desktops, compatible with eBird and Scythebill:
it imports your eBird data and saves sightings ready to upload to eBird (see
[docs/EBIRD.md](docs/EBIRD.md)), and opens and saves Scythebill .bsxm files exactly as Scythebill
writes them.

## Install on Fedora

```bash
scripts/build-rpm.sh                                   # the app, its taxonomy code and a data pack from your Scythebill checkout
sudo dnf install dist/rpm/RPMS/noarch/pipit-*.rpm      # then start Pipit from the Plasma menu
```

To build packages for other people, without the data pack, run `scripts/build-release.sh`. It needs only `podman`.

See [docs/PACKAGING.md](docs/PACKAGING.md).

## Run it from a checkout

```bash
python3 -m venv --system-site-packages .venv
.venv/bin/pip install -e './taxonomy[packbuild]' -e . pytest ruff mypy
.venv/bin/pipit-build-pack         # build the taxonomy data pack from a Scythebill checkout
.venv/bin/pipit-list import List.bsxm List.pipit   # a Scythebill list into Pipit
.venv/bin/pipit-list export List.pipit Copy.bsxm   # and back, exactly as Scythebill writes it
.venv/bin/pipit --list List.pipit  # opens maximized; Ctrl+2 enters sightings, F1 shows every key
.venv/bin/pipit --install-desktop  # add Pipit to the Plasma menu for this user
scripts/ci.sh                      # lint, types and tests
```

Status: milestones M0 to M9 are done: the app shell, the data pack and search, lists (.bsxm import and export, storage, undo, backups), entering sightings, browsing species, locations and trips, queries and reports (with eBird and CSV import and export), the special reports and maps, and taxonomy upgrades and your list's own taxonomies (M8), and Fedora RPMs (M9, see docs/PACKAGING.md). A Flatpak is deferred. See the guides in [docs/](docs/).
