# The taxonomy code is a distribution of its own

The code that reads, finds and builds the data pack, the taxon model, how a taxon is stored in a row, and the species search live in a second distribution in this repository, `pipit-taxonomy` (in `taxonomy/`, imported as `pipit_taxonomy`), with its own RPM. Pipit depends on it; it does not depend on Pipit, and a test fails if anything in it imports `pipit`. The data pack keeps its name and folders, and `pipit-datapack` needs neither RPM.

We chose this so that another app reading the pack (a media manager that records identifications in the same taxa as a sighting, issue #32) agrees with Pipit on what a species is called, what typing "her gu" finds, how a taxon is stored and which pack file is current, without installing Pipit.

## Considered Options

- **Keep the `pipit.*` import names**, with the shared modules in a `pipit` namespace package. Dropped: `pipit/__init__.py` exists, so two distributions can't both own `pipit`, and with one name the test that the package stands alone can't tell the two apart.
- **A repository of its own.** Dropped: a pack format change would land in two repositories, and Pipit's use of it in a second commit.
- **A second spec file.** Dropped for now: one spec builds all three RPMs from one tree, so they share a version and are always built together.

## Consequences

- Moved in: `datapack` (with `locate`, the pack folders and `find_pack`, which were Pipit's `config.paths` and `storage.cli`), `taxa` (with `taxon_rows`, which was `storage.taxon_rows`), `search`, `packbuild` (with `pipit-build-pack`), and `maps.outlines` and `maps.projection`, because the pack stores outlines in that encoding and projection. Drawing them (`maps.clip`, `maps.geography`, the map view) stays in Pipit.
- `PredefinedLocations` stays in Pipit: it works on Pipit's location model. The pack gives the rows (`DataPack.location_rows`), and `pipit.domain.locations.predefined_locations(pack)` builds it.
- The pack folders keep Pipit's name (`~/.local/share/pipit/packs`, `<XDG_DATA_DIRS>/pipit/packs`) whichever app reads them, so a machine has one current pack.
- The taxonomy upgrade's mapping core (what a taxon recorded in an older taxonomy becomes, or why that can't be settled) moved in as `pipit_taxonomy.upgrade` (issue #81), so the media manager settles a split as Pipit does. Applying it to a list (sightings, custom checklists, the notice, Resolve splits) stays in `pipit.upgrade`.
- Development installs `./taxonomy` before `.`: `pip install -e './taxonomy[packbuild]' -e .`. `uv` sees the two as a workspace.
- The RPM's build dependencies for Pipit's runtime are listed by hand (`%pyproject_buildrequires -R`), because the generator would ask for `python3dist(pipit-taxonomy)`, which the same build makes.
- Another app is built separately from Pipit, so a newer package can end up under an older build of it. The package therefore has an interface number, `pipit_taxonomy.INTERFACE_VERSION`, which goes up only when something another app may rely on is removed, renamed or changes meaning; the package's own version follows Pipit's releases and is not the signal. `docs/TAXONOMY_INTERFACE.md` lists what is covered (calls and fields in `datapack`, `taxa`, `search` and `upgrade`, and the `pipit-build-pack` command; not `maps` or the insides of `packbuild`), and `taxonomy/tests/test_interface.py` pins it. The RPM provides the number as `pipit-taxonomy(interface)`, taken from the code, for the other app's RPM to require exactly. The pack's format stays a separate number, and the error for a pack in another format carries both formats and names no app. (Amended in issue #182.)
- The oracle corpus (`tests/fixtures/oracle`) stays one corpus; the taxonomy tests that compare with Scythebill read it from there and need a Scythebill checkout anyway.

Decided in issue #80.
