# pipit-taxonomy

Pipit's taxonomy code as a package of its own, for every app that reads Pipit's data pack, so
they agree on what a species is called and what a search finds. It holds:

- `pipit_taxonomy.datapack`: the pack reader and its schema, and where packs are looked for
  (`locate`);
- `pipit_taxonomy.taxa`: the taxon model, sighting taxa and how they are stored
  (`taxon_rows`), the AviList mapped view;
- `pipit_taxonomy.search`: the species search and its ranking;
- `pipit_taxonomy.upgrade`: the taxonomy upgrade's mapping core, what a taxon recorded in an
  older eBird/Clements taxonomy becomes in the pack's (or why that can't be settled);
- `pipit_taxonomy.maps`: the map projection and the outline encoding the pack stores;
- `pipit_taxonomy.packbuild`: the pack builder, `pipit-build-pack` (needs `shapely`).

It does not depend on Pipit. See `docs/DATA_PACK.md` and `docs/PACKAGING.md` in the
repository root.

## For other apps

`pipit_taxonomy.INTERFACE_VERSION` is 1. `docs/TAXONOMY_INTERFACE.md` lists the calls and
fields another app may rely on, and the number goes up when one of them is removed, renamed
or changes meaning. Additions don't raise it, and nothing outside the list is covered:
`maps` and the insides of `packbuild` are not. The RPM provides the number as
`pipit-taxonomy(interface)`, for an app's RPM to require.
