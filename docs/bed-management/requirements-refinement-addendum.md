# Bed Management Requirements Refinement Addendum

This document records decisions from requirements grooming for HealthCentral v16 Bed Management. It supplements the Level 2 PRD (`Bed management.docx`). It does not replace or change that document.

**Status:** Agreed in grooming sessions (Rounds 1–3). **Superseded for open questions** by [functional-specification-consolidated.md](./functional-specification-consolidated.md) §16 (v1.0 BA-final). FHIR mapping: [ADR 0002](../adr/0002-bed-management-fhir-mapping.md) (U-11). Pending with Atul only: U-13.  
**Audience:** Product and development.  
**Code baseline reviewed:** `health-central-v16` branch, Healthcare module inpatient and service unit workflows.

## Scope

Requirements grooming covers Phase 1, Phase 2, and Phase 3 capabilities described in the PRD. Delivery may still ship in waves. The full capability set is in scope for design and acceptance planning.

## Agreed design decisions

### Dual-layer model

1. Physical occupancy and operational readiness are separate concepts.
2. Only beds in hospital-configured **allocatable** operational states appear in the open pool for admit and transfer.
3. **Reserved** and **Held for return** beds are **protected**. They are not offered to other patients.

### Procedure and OT movement

1. When a patient moves to OT or a procedure unit, the home bed is **Held for return**.
2. The patient is recorded at the procedure location on occupancy history.
3. The home bed is not Vacant and is not treated as occupied by a physically present patient.
4. On return, the default is the held home bed if it is still valid for that patient.
5. Assignment to another eligible bed releases the hold with an audit record.

### Discharge and cleaning

1. **Discharge Scheduled** is planning only. The bed stays physically occupied until discharge completes.
2. After completed discharge, the bed moves to Cleaning, Ready, or Vacant per hospital configuration.
3. A global **Healthcare Settings** flag controls whether post-discharge cleaning is required before Ready or Vacant.
4. Hospitals with housekeeping may still configure skip to Ready or Vacant.
5. Ward-level overrides are a future enhancement. v1 uses global settings.

### Reservation

1. The system prevents overlapping reservations or allocations for the same bed.
2. Authorised override needs a separate permission, a reason, and an audit record.
3. Expired reservations auto-release and notify stakeholders.
4. Auto-release runs only when no active admission or valid allocation links to the reservation.
5. Manual extension needs permission and an audit record.

### Transfer approval

1. Transfer approval is configurable and **disabled by default**.
2. When enabled, destination ward authorised users approve transfers.

### Concurrency

1. The first successful allocation wins.
2. A second concurrent attempt gets a clear error and should refresh bed information.
3. Inpatient admit and transfer should align with row-level protection used elsewhere (for example Emergency bed assignment).

### Suitability rules

1. Default behaviour is warning plus authorised override with a recorded reason.
2. Hospitals may configure individual rules as hard blocks.

### Deactivated service units

1. Deactivated beds are excluded from new allocations and from the active capacity denominator.
2. They remain in the hierarchy and historical reports.
3. Deactivation does not delete or disrupt existing occupancies or history.

### Maintenance and Blocked

1. **Maintenance** uses a tracked workflow: start, expected completion, completion.
2. **Blocked** is for administrative or clinical holds without a maintenance task.
3. Both prevent new allocation.

### Patient transport

1. Transport is part of Bed Management workflows, not a standalone transport product.
2. Transport requests link to admission, transfer, and procedure movement.
3. Transport uses the same permission and audit patterns as other bed movements.

### Bed board

1. The bed board is a consolidated operational view: availability, occupancy, operational status, and permitted patient summaries.
2. Users navigate to the Inpatient Record from the board.
3. Actions on the board use the same backend permissions and validations as desk workflows. The board does not grant extra privilege.

### KPIs

1. **Bed turnaround:** from occupancy check-out until operational Ready or Vacant.
2. **Cleaning duration:** from cleaning start to cleaning completion only.
3. These metrics are separate. Document calculation rules in report specifications.

### FHIR design gate

1. Bed Management workflows do not depend on FHIR. The data model stays FHIR-compatible.
2. Before new bed-related DocTypes or fields ship, align with [ADR 0002](../adr/0002-bed-management-fhir-mapping.md) (Location, Encounter.location, Task, operationalStatus, extensions for custom states).
3. Live FHIR sync to Medplum is not required in v1 or v2.

### Ward-based nursing access

1. Extend the existing **WardScope** pattern: User Permissions on **Healthcare Service Unit**.
2. Enforce ward scope on bed board, Inpatient Record access, lists, search, reports, dashboards, and APIs.
3. UI filtering alone is not enough.

## Current product vs agreed target

| Topic | Today in codebase | Agreed target |
| --- | --- | --- |
| Bed status field | `Healthcare Service Unit.occupancy_status`: Vacant, Occupied | Operational readiness model with multiple states; separate physical occupancy |
| Procedure away from ward | Ward bed may remain Occupied while patient at OT | Held for return plus procedure location on history |
| Discharge | Bed set Vacant on checkout | Configurable path through Cleaning or skip to Ready or Vacant |
| Reservation | Not present | Full PRD reservation rules with expiry and conflict checks |
| Cleaning / maintenance | Not present | Phase 2 workflows per PRD |
| Transfer reason / approval | No reason field; no approval queue | Configurable approval; audit enhancements per PRD |
| Concurrency on admit | Cached Vacant check without `for_update` | First-wins with database-level protection |
| Ward scope | `WardScope` on nursing chart APIs | Same pattern across bed management surfaces |
| Bed board | Service unit tree plus reports | New consolidated board per PRD |
| Transport | Not present | Linked requests per PRD |

## Operational status lifecycle (draft)

The product team must approve the final state list and transition matrix before build. This sketch reflects grooming decisions.

```mermaid
stateDiagram-v2
  direction LR
  [*] --> Vacant: configured allocatable
  [*] --> Ready: configured allocatable
  Vacant --> Reserved: reserve
  Ready --> Reserved: reserve
  Reserved --> Vacant: expiry or cancel
  Reserved --> Ready: admit linked patient
  Vacant --> OccupiedPresent: admit
  Ready --> OccupiedPresent: admit
  OccupiedPresent --> Cleaning: discharge complete
  OccupiedPresent --> HeldForReturn: procedure transfer
  HeldForReturn --> OccupiedPresent: return to home bed
  HeldForReturn --> Vacant: release hold reassign
  Cleaning --> Ready: cleaning complete
  Cleaning --> Vacant: skip per settings
  Vacant --> Maintenance: start maintenance
  Ready --> Maintenance: start maintenance
  Maintenance --> Ready: complete
  Maintenance --> Vacant: complete
  Vacant --> Blocked: block
  Ready --> Blocked: block
  Blocked --> Vacant: unblock
  Blocked --> Ready: unblock
```

Note: Patient physically present at bed is derived from Inpatient Occupancy; it is not an eighth operational select. Authoritative operational states (v1.0): Vacant, Ready for allocation, Reserved, Cleaning, Maintenance, Blocked, Held for return. See functional spec §4.6–4.8.

## Traceability to existing DocTypes

| Concept | Primary DocType today | Expected evolution |
| --- | --- | --- |
| Bed hierarchy | Healthcare Service Unit | Add operational attributes; deactivation; readiness states |
| Stay | Inpatient Record | Links to reservation; transfer approval; transport |
| Occupancy periods | Inpatient Occupancy | Procedure location; timestamps for transfer reason |
| Unit type | Healthcare Service Unit Type | Billable and category attributes per PRD |
| Settings | Healthcare Settings | Post-discharge cleaning skip; transfer approval toggle |
| Ward permissions | User Permission on Healthcare Service Unit | Extended enforcement beyond nursing APIs |

## Remaining open items

**Final in functional spec v1.0 (§16):** U-01–U-12 (including **BED-166**, **Phase 2 transport**, and **FHIR mapping** per U-11 / ADR 0002).

**Pending discussion with Atul:**

1. **U-13:** Issue tracker Plane vs GitHub — no ticket publish until decided.

**Documentation hygiene (unchanged Level 2 Word):** duplicate Section 5.17, section numbering typos.

**Future scope (unchanged):** Predictive forecasting (**BED-140**) remains Future per PRD unless promoted.

## Suggested acceptance themes

Use these themes when writing test scenarios. They do not replace per-requirement acceptance criteria.

1. Two users cannot occupy the same bed; second attempt fails with a clear message.
2. Reserved bed rejects unrelated admit; linked patient admit succeeds per rules.
3. Procedure transfer sets home bed to Held for return; patient location shows procedure unit.
4. Return defaults to home bed; reassignment releases hold with audit.
5. Discharge Scheduled does not free bed; completed discharge follows cleaning or skip settings.
6. Expired reservation releases only when no linked active admission.
7. Deactivated bed excluded from allocation list and capacity KPI denominator.
8. Ward-scoped nurse cannot open out-of-ward inpatient record via URL or API.
9. Suitability warning allows override with reason; hard-block rule prevents submit.
10. Bed board action denied when desk workflow would deny the same action.

## References

- Level 2 PRD: `Bed management.docx` (unchanged).
- Glossary: [GLOSSARY.md](./GLOSSARY.md).
- Code: `healthcare/healthcare/doctype/inpatient_record/`, `healthcare_service_unit/`, `healthcare/healthcare/api/nursing_common.py` (`WardScope`).