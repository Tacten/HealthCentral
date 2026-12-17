# setup-matt-pocock-skills

Run the **setup-matt-pocock-skills** skill from `.agents/skills/setup-matt-pocock-skills/SKILL.md`.

This repo is already configured (`docs/agents/issue-tracker.md`, `triage-labels.md`, `domain.md`, `AGENTS.md`). Re-run only to change the issue tracker or domain layout.

To (re)install the skill packages on `develop`:

```bash
npx skills@latest add mattpocock/skills --skill=implement --skill=tdd --skill=code-review --skill=setup-matt-pocock-skills
```

Then symlink into `.cursor/skills/` if needed and commit `skills-lock.json` plus `.agents/skills/`.
