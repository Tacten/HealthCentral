# ADR 0001: Dual-layer bed status (physical occupancy vs operational readiness)

## Status

Accepted (requirements grooming and functional spec v1.0 — U-01, U-02). Implementation pending technical design. FHIR resource mapping is **ADR 0002** (U-11).

## Context

HealthCentral today stores bed availability mainly on `Healthcare Service Unit.occupancy_status` with values Vacant and Occupied. Inpatient stays use `Inpatient Occupancy` child rows on `Inpatient Record`. Procedure transfers can leave a ward bed marked Occupied while the patient is at another unit.

The Level 2 Bed Management PRD needs more operational states (Reserved, Cleaning, Maintenance, Blocked, Ready, Held for return). Product grooming agreed to separate physical occupancy from operational readiness.

## Decision

1. The product will model **physical occupancy** (patient location on the stay) separately from **operational readiness** (whether a bed may be allocated to a patient).
2. Hospitals configure which operational states are **allocatable** for the open pool.
3. **Reserved** and **Held for return** are protected states. They are not in the open pool.
4. OT and procedure movement uses **Held for return** on the home bed and records the patient at the procedure unit on occupancy history.
5. New bed-related schema changes must follow **ADR 0002** before implementation (live sync not required in v1 or v2).

6. **Operational readiness states:** Vacant, Ready for allocation, Reserved, Cleaning, Maintenance, Blocked, Held for return. Transition rules and role authority are defined in the functional specification §4.6.

7. **Healthcare Settings:** default allocatable states are Vacant and Ready for allocation; hospitals may restrict to Vacant only. Reserved and Held for return are never open-pool states.

## Consequences

### Positive

- Bed board and reports can show accurate availability without conflating "patient away for procedure" with Vacant or with patient-present occupancy.
- Housekeeping and maintenance fit without overloading Vacant or Occupied.
- Reservation and concurrency rules have a clear target model.

### Negative

- Migrating from a single `occupancy_status` field needs a careful transition and regression tests.
- More states require a documented transition matrix and role permissions.

## Alternatives considered

1. **Expand Vacant or Occupied enum only.** Rejected. Cannot express Reserved, Cleaning, or Held for return without overloading meaning.
2. **Operational status only, no occupancy table changes.** Rejected. Procedure location and history need consistent occupancy rows.

## FHIR mapping

See **[ADR 0002](./0002-bed-management-fhir-mapping.md)**. Bed workflows do not depend on FHIR; the data model stays FHIR-compatible.