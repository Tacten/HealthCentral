# Domain Docs

How the engineering skills should consume this repo's domain documentation when exploring the codebase.

## Before exploring, read these

- **Healthcare / Frappe app**: follow `.cursor/rules/frappe-skills.mdc` and skills under `.cursor/skills/` (frappe-app-dev, code-style, technical-writing, frappe-code-review).
- **Engineering workflow**: `implement`, `tdd`, and `code-review` (mattpocock/skills) for spec-driven delivery and review.
- **Bed Management**: `docs/bed-management/GLOSSARY.md`, `docs/bed-management/functional-specification-consolidated.md`, `docs/bed-management/traceability-register.md`.
- **`docs/adr/`**: read ADRs that touch the area you're about to work in (for example `0001-bed-management-dual-layer-status.md`, `0002-bed-management-fhir-mapping.md`).

If a glossary file does not exist for your topic, proceed without flagging absence unless the user asked for domain modeling.

## File structure (this repo)

```
/
├── healthcare/                 # Frappe Healthcare app source
├── docs/
│   ├── adr/
│   └── bed-management/
│       ├── GLOSSARY.md
│       └── functional-specification-consolidated.md
└── .cursor/skills/             # Frappe + UI skills (symlinked from .agents/skills where applicable)
```

## Use the glossary's vocabulary

When your output names a Bed Management concept, use terms from `docs/bed-management/GLOSSARY.md`. Do not drift to synonyms the glossary avoids.

## Flag ADR conflicts

If your output contradicts an existing ADR, surface it explicitly rather than silently overriding.