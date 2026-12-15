# Bed Management Glossary

Terms for Bed Management in HealthCentral. This file defines language only. It is not a functional specification.

## Allocatable

An operational readiness state in which a bed may be assigned to a patient through admit or transfer, subject to permissions and suitability rules. Hospitals configure which states count as allocatable (for example Vacant and Ready for allocation).

## Blocked

An operational readiness state that prevents new allocation for administrative or clinical reasons, without a maintenance workflow. A reason and audit record are required when blocking.

## Cleaning

An operational readiness state after discharge (or manual initiation) while housekeeping completes bed turnaround. The bed is not allocatable until cleaning is complete or the hospital skips cleaning per configuration.

## Discharge Scheduled

An inpatient planning status. The patient remains physically in the bed until discharge is completed. Scheduling alone does not release the bed.

## Held for return

An operational readiness state for the patient's home ward bed during OT or procedure movement. The bed is not Vacant and not treated as occupied by a physically present patient. The patient's current location is the procedure or OT unit on occupancy history.

## Maintenance

An operational readiness state for a bed under tracked maintenance work, with start date, expected completion, and completion confirmation. The bed is not allocatable while maintenance is active.

## Operational readiness

Whether a bed may be offered for a new allocation, independent of whether a patient is physically present. Examples include Vacant, Ready, Reserved, Cleaning, Maintenance, Blocked, and Held for return.

## Physical occupancy

Which patient is linked to which bed or location for a period on the inpatient stay, recorded on Inpatient Occupancy and related workflows. **Authoritative source:** active Inpatient Occupancy rows on the stay (not a duplicate patient field on the bed). If physical occupancy is active at a bed with the patient present, the bed is not in the open allocatable pool.

## Protected bed

A bed in Reserved or Held for return. It is not in the general allocatable pool. It stays tied to a reservation or a specific patient as defined by rules.

## Ready for allocation

An operational readiness state that means the bed passed readiness checks (including cleaning when required) and is allocatable if the hospital includes Ready in its allocatable states.

## Reserved

An operational readiness state that holds a bed for a planned admission or time window. The bed is not allocatable to other patients. Rules define overlap prevention and expiry.

## Vacant

An operational readiness state in which no patient is physically present and the bed is allocatable if the hospital includes Vacant in its allocatable states.

## Bed Management administrator permission

An explicit permission (for example on Healthcare Administrator or a dedicated role right) that grants hospital-wide Bed Management configuration and operational visibility without bypassing patient-level privacy rules. It does not grant unrestricted clinical access to all patient records.

## FHIR-compatible data model

The internal Bed Management schema can map to FHIR resources without changing how workflows run in HealthCentral. Mapping rules are in ADR 0002. Live FHIR synchronisation is not required for day-to-day bed operations in v1 or v2.

## Internal status code

The product source of truth for operational readiness (for example Reserved or Held for return). When exporting to FHIR, the team maps internal codes to Location.operationalStatus and to FHIR extensions where standard codes do not apply.