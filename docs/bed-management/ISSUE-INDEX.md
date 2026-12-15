# Bed Management — GitHub issue index

**Epic:** [#328 — delivery epic](https://github.com/Tacten/HealthCentral/issues/328)

**Specification:** `docs/bed-management/functional-specification-consolidated.md` v1.0

## Canonical implementation issues (19)

| Epic | Phase | Issue | Title |
| --- | --- | --- | --- |
| BM-E02 core | 1 | [#323](https://github.com/Tacten/HealthCentral/issues/323) | Operational readiness dual-layer foundation |
| BM-E04/05 | 1 | [#324](https://github.com/Tacten/HealthCentral/issues/324) | Allocatable admit/transfer + concurrency |
| BM-E03 | 1 | [#325](https://github.com/Tacten/HealthCentral/issues/325) | Bed reservation expiry and overlap |
| BM-E06/08 | 1 | [#326](https://github.com/Tacten/HealthCentral/issues/326) | Procedure hold + post-discharge cleaning entry |
| BM-E07 | 1 | [#327](https://github.com/Tacten/HealthCentral/issues/327) | Inpatient Bed Board (BED-166) |
| BM-E01 | 1 | [#329](https://github.com/Tacten/HealthCentral/issues/329) | Bed attributes and unit deactivation |
| BM-E02/10 | 1 | [#330](https://github.com/Tacten/HealthCentral/issues/330) | Administrative Blocked holds |
| BM-E04 | 1 | [#331](https://github.com/Tacten/HealthCentral/issues/331) | Suitability warnings and override |
| BM-E05 | 1 | [#332](https://github.com/Tacten/HealthCentral/issues/332) | Transfer approval and arrival confirmation |
| BM-E08 | 1 | [#333](https://github.com/Tacten/HealthCentral/issues/333) | Discharge barriers and scheduled retention |
| BM-E09 | 2 | [#334](https://github.com/Tacten/HealthCentral/issues/334) | Housekeeping User + cleaning lifecycle |
| BM-E10 | 2 | [#335](https://github.com/Tacten/HealthCentral/issues/335) | Maintenance + return-to-service |
| BM-E11 | 2 | [#340](https://github.com/Tacten/HealthCentral/issues/340) | Configurable suitability rules |
| BM-E12 | 2 | [#341](https://github.com/Tacten/HealthCentral/issues/341) | Patient transport Phase 2 |
| BM-E15 | 2 | [#342](https://github.com/Tacten/HealthCentral/issues/342) | In-app and email notifications |
| BM-E16 | 2 | [#343](https://github.com/Tacten/HealthCentral/issues/343) | Audit, overrides, bed admin permission |
| BM-E13 | 3 | [#344](https://github.com/Tacten/HealthCentral/issues/344) | Operational reports and KPI reconciliation |
| BM-E14 | 3 | [#345](https://github.com/Tacten/HealthCentral/issues/345) | Capacity planning and thresholds |
| BM-E17 | Design | [#346](https://github.com/Tacten/HealthCentral/issues/346) | FHIR-compatible mapping layer (ADR 0002) |

## Frontier (start when blockers closed)

- **#323** — blocks most of the programme

## Duplicates / noise (close manually)

Agent token cannot close issues. Close as duplicate:

| Close | Keep |
| --- | --- |
| [#336](https://github.com/Tacten/HealthCentral/issues/336), [#337](https://github.com/Tacten/HealthCentral/issues/337) | #334, #335 |
| [#338](https://github.com/Tacten/HealthCentral/issues/338), [#339](https://github.com/Tacten/HealthCentral/issues/339) | #340, #341 |
| [#322](https://github.com/Tacten/HealthCentral/issues/322) | (test) |

## Explicitly not ticketed (Future per spec)

- **BED-140** advanced predictive forecasting
- **BED-150** advanced overdue escalation
- Live **Medplum** synchronisation (v1–v2 out of scope)

## BM-E01–E17 coverage

All epics have at least one issue except Future-only scope in E14 (BED-140).