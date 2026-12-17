# HealthCentral — agent instructions

Frappe Healthcare on ERPNext v16. See `.cursor/rules/` for always-on Frappe skills.

## Agent skills

### Issue tracker

Issues and specs are tracked in **GitHub Issues** on `Tacten/HealthCentral` (use `gh`). See `docs/agents/issue-tracker.md`.

### Triage labels

Default Matt Pocock vocabulary: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Bed Management glossary and spec under `docs/bed-management/`; ADRs under `docs/adr/`. See `docs/agents/domain.md`.

### Matt Pocock engineering skills

Vendored under `.agents/skills/` (symlinks in `.cursor/skills/`): `implement`, `tdd`, `code-review`, plus `setup-matt-pocock-skills` for one-time tracker/domain configuration. Locked in `skills-lock.json`. Frappe skills remain separate (`frappe-app-dev`, `frappe-code-review`, etc.).