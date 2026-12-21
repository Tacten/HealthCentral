# ADR 0002: Bed Management FHIR resource mapping

## Status

Accepted (functional spec v1.0 — **U-11**). Bed Management workflows stay independent of FHIR. The internal data model must stay **FHIR-compatible**. Live synchronisation to Medplum is **out of scope** for v1 and v2 (BED-164 Future).

## Context

HealthCentral Bed Management adds operational readiness, reservations, cleaning, maintenance, and ward-scoped bed operations on top of existing Healthcare Service Unit and Inpatient Record models. Level 2 requires FHIR-aware design (BED-161–165, BR-13). ADR 0001 defines dual-layer status. The product must record bed state and patient location in a form that can map to FHIR without driving workflow logic through FHIR APIs.

## Decision

1. **Workflow independence:** Admit, transfer, discharge, reservation, cleaning, maintenance, and board behaviour run on the authoritative Frappe documents and controllers. FHIR defines how those facts **export** or **sync** later. No v1 or v2 feature may require a live FHIR server to complete a bed workflow.

2. **Bed and ward hierarchy:** Represent hospital, block, ward, room, and bed as **FHIR Location** resources. Use **`partOf`** for parent hierarchy. Map from `Healthcare Service Unit` tree nodes to `Location` type and physical or logical placement as appropriate.

3. **Patient bed allocation and movement:** Represent the inpatient stay as **Encounter**. Record where the patient was during the admission with **`Encounter.location`** entries. Each entry uses **`period.start`** and **`period.end`** (when closed). Map from **Inpatient Occupancy** rows (and stay-level encounter identity on **Inpatient Record**).

4. **Cleaning and maintenance:** Represent housekeeping and maintenance work as **FHIR Task** resources linked to the bed **Location** and, when relevant, the **Encounter** or internal task record.

5. **Bed operational status:** Use **`Location.operationalStatus`** wherever the standard FHIR element and HL7 v2 Table 0116 codes fit (for example unoccupied, occupied, housekeeping, closed, contaminated). The authoritative operational state in the product remains the internal readiness model (ADR 0001, seven states).

6. **Custom bed statuses:** For **Reserved**, **Held for return**, and **Ready for allocation** (and any other state without a suitable standard `operationalStatus` code), store **internal status codes** as the source of truth. When serialising to FHIR, use **FHIR extensions** on `Location` (and on `Task` or `Encounter` when the fact is stay-specific) as required. Extension structure, canonical URLs, and profile bindings are technical deliverables during implementation; they do not change the mapping rules above.

7. **Reservations:** Model reservation windows in the product (Bed Reservation or equivalent). Map reservation intent to FHIR through **Location** extensions and/or **Encounter** planning fields as the technical profile defines. Reservation must not create `Encounter.location` occupancy until admit allocates the patient.

## Consequences

### Positive

- Implementers can shape Frappe schema and APIs first while keeping a clear FHIR export path.
- Standard resources (Location, Encounter, Task) match common US Core and international patterns for facility and encounter location.
- Custom states stay explicit through extensions instead of overloading Vacant or Occupied semantics.

### Negative

- The team must maintain a mapping table from internal codes to FHIR `operationalStatus` and extensions.
- Profile and extension URLs need governance before any external sync ships.

## Alternatives considered

1. **FHIR-first workflows (Medplum as source of truth).** Rejected for v1 and v2. Conflicts with Desk-first architecture and grooming scope.

2. **Map all states only to `operationalStatus` without extensions.** Rejected. Reserved, Held for return, and Ready for allocation do not have one-to-one standard codes.

3. **Use only internal JSON with no FHIR shape.** Rejected. Conflicts with BED-161–165 and NFR-010.

## References

- [ADR 0001](./0001-bed-management-dual-layer-status.md) — dual-layer operational readiness
- Functional specification §15 — integration summary
- Functional specification U-11 — decisions register
- [FHIR mapping implementation](../bed-management/fhir-mapping-implementation.md) — codes, extensions, and module entry points