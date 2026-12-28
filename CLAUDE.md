# Pipit

A keyboard-first PySide6/QML bird list app for Linux, compatible with Scythebill and eBird. Use the words in
`GLOSSARY.md`.

## Eric's real data

Eric keeps his own bird list in Pipit. With no arguments, the app reopens the last list used, and `--list` changes which
list that is. Give every dev run its own settings and data, and a copy or a made-up list:

```bash
XDG_CONFIG_HOME=/tmp/pipit-dev/config XDG_DATA_HOME=/tmp/pipit-dev/data .venv/bin/pipit --list <scratch list>
```

- For a made-up list, import a file from `tests/fixtures/bsxm/` with `.venv/bin/pipit-list import`.
- His `.bsxm` and `.pipit` files are private: they stay on his machines, out of commits, issues and PRs. Tests read
  his list only through the `PIPIT_PRIVATE_*` variables, in tests marked `private`.
- The data pack holds eBird/Clements data. Build it locally and never publish it.

## Matching Scythebill

- Pipit gives Scythebill's results, and writes `.bsxm` files byte for byte as Scythebill does. Port behaviour from the
  Scythebill checkout (`~/Projects/scythebill-birdlist`), and test it against output recorded from Scythebill's own
  code by `tools/oracle/`.
- Where Pipit differs on purpose, Eric decides, and the feature's guide in `docs/` says how and why.

## How work goes

- One branch and one PR per piece of work. Eric decides when a PR merges. In a stack of PRs, retarget the next one to
  `main` after each merge.
- Before committing, run `scripts/ci.sh`: every gate must pass. Run one full suite at a time, since each needs about
  3 GB of memory. For setting up `.venv` and what each test covers, see `docs/TESTING.md`.
- Core modules stay free of Qt: add new ones to `CORE_MODULES` in `tests/test_smoke.py`.
- `taxonomy/` never imports `pipit`. Another app, Wingbeat, reads the same data pack: bump `PACK_FORMAT` when a table
  changes, and tell Eric that Wingbeat is affected.
- Wingbeat is built on the calls and fields `docs/TAXONOMY_INTERFACE.md` lists. Before removing, renaming or changing
  the meaning of one, read that guide's "Its version".
- Every action works from the keyboard.
- UI follows `docs/DESIGN_SYSTEM.md`, with every colour, size and spacing from `Theme.qml`. A UI change is done when
  you've taken a screenshot of every screen it affects (see Screenshots in `docs/TESTING.md`), looked at each one, and
  it matches the design system.

## Which guide to read

Before changing a feature, read the sections of its guide that cover the change (list the headings with `grep -n '^#'`),
and update them in the same PR:

- **Lists, storage, undo, backups:** `docs/LISTS.md`
- **Reading a list from another app (Wingbeat):** `docs/LIST_READER.md`
- **Entering sightings and trips:** `docs/ENTERING.md`
- **Species, locations and trips screens:** `docs/BROWSING.md`
- **Queries, reports, spreadsheets:** `docs/QUERIES.md`
- **Special reports and maps:** `docs/SPECIAL.md`
- **eBird and CSV import and export:** `docs/EBIRD.md`
- **Data pack and taxonomy:** `docs/DATA_PACK.md`
- **What another app (Wingbeat) may use of `taxonomy/`:** `docs/TAXONOMY_INTERFACE.md`
- **RPMs:** `docs/PACKAGING.md`

## Agent skills

- **Issue tracker:** GitHub Issues on `eds-austin/pipit`, through the `gh` CLI. See `docs/agents/issue-tracker.md`.
- **Triage labels:** see `docs/agents/triage-labels.md`.
- **Domain docs:** single-context, with `GLOSSARY.md` and `docs/adr/`. See `docs/agents/domain.md`.
