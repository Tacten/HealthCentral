# Bed Management — Master Traceability Register

**Purpose:** Single register linking BED IDs, phases, epics, user stories, acceptance criteria sources, and grooming decisions.  
**Status:** Version 1.0 — aligns with BA-final functional spec; GitHub Issues (U-13); U-11 in ADR 0002.  
**Level 2 / Level 3 Word sources:** Unchanged on disk.

## How to use

| Column | Description |
| --- | --- |
| BED ID | Level 2 requirement ID (**BED-166** included as New in consolidated baseline) |
| Classification | Existing / Enhancement / New / Future |
| Phase | 1 Core / 2 Operations / 3 Intelligence |
| Epic | BM-E01–E17 |
| Story | BM-US-001–072 |
| Grooming | Reference to addendum or spec § |
| AC source | L3 story AC, consolidated spec §, or **FLAG-DEFECT** (do not use erroneous L3 bullets) |

## Requirement IDs in scope

- **BED-001–BED-165** (Level 2 baseline).
- **BED-166** — **New** (final): Inpatient workspace Bed Board entry and ward-default view → **BM-US-072** (spec §16.6, U-10).
- **BED-167–169** — Ward assignment and ward-scoped access (Level 2 §5.17).
- **NFR-001–NFR-013**.

## Stories with defective Level 3 acceptance criteria (FLAG-DEFECT)

Do not implement from copied bullets; use BED ID + consolidated spec + story title:

- BM-US-042 (maintenance completion)
- BM-US-047, BM-US-050 (transport)
- BM-US-053 (reports — wrong bullets)
- BM-US-057 (capacity — wrong bullets)
- Several housekeeping stories (035–039) share duplicate AC blocks — use BED-077–087 intent in spec.

## Grooming decisions index

See [requirements-refinement-addendum.md](./requirements-refinement-addendum.md) and [functional-specification-consolidated.md](./functional-specification-consolidated.md) §16 (decisions register).

## FHIR mapping (U-11)

Documented in [ADR 0002](../adr/0002-bed-management-fhir-mapping.md) and functional spec §15. Workflows stay Frappe-authoritative; live Medplum sync is Future (BED-164).

## Issue tracker (U-13)

GitHub Issues on `Tacten/HealthCentral` — see [docs/agents/issue-tracker.md](../agents/issue-tracker.md). Programme epic: [#328](https://github.com/Tacten/HealthCentral/issues/328).

## Register export

Maintain the authoritative spreadsheet in team tooling; export snapshots to `docs/bed-management/traceability-register.csv` when the team chooses.