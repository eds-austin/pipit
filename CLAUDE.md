# Pipit

## Agent skills

### Issue tracker

Issues live in GitHub Issues for eds-austin/pipit, via the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

The five default labels: needs-triage, needs-info, ready-for-agent, ready-for-human, wontfix. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.

## Quality gates

Before committing, run `scripts/ci.sh`: every gate must pass. For setting up `.venv` and what each test covers, see `docs/TESTING.md`.
