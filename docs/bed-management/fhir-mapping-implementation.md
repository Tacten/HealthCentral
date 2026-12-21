# Bed Management FHIR mapping (implementation)

This document records **implementation choices** for [ADR 0002](../adr/0002-bed-management-fhir-mapping.md) (U-11, BED-161–165). Frappe documents remain authoritative; FHIR JSON is for export and tests only.

## Extension and terminology URLs

| Artifact | URL |
| --- | --- |
| Operational readiness extension | `https://healthcentral.tacten.co/fhir/StructureDefinition/bed-operational-readiness` |
| Bed task type code system | `https://healthcentral.tacten.co/fhir/CodeSystem/bed-task-type` |
| HL7 operational status (Table 0116) | `http://terminology.hl7.org/CodeSystem/v2-0116` |
| Location physical type | `http://terminology.hl7.org/CodeSystem/location-physical-type` |

## Healthcare Service Unit → Location

| HSU shape | `physicalType` | `mode` |
| --- | --- | --- |
| Group node (`is_group`) | `wa` (ward) or `si` (site) when root | `instance` |
| Inpatient bed (`inpatient_occupancy`) | `bd` (bed) | `instance` |
| Other leaf unit | `co` (corridor) or `ro` (room) as fallback | `instance` |

`partOf` references the parent HSU when `parent_healthcare_service_unit` is set. Logical id is the scrubbed HSU `name`.

## Operational readiness → Location.operationalStatus + extension

| Internal state | `v2-0116` code | Extension `valueCode` |
| --- | --- | --- |
| Vacant | `U` (Unoccupied) | — |
| Ready for allocation | `U` | `ready-for-allocation` |
| Reserved | `C` (Closed) | `reserved` |
| Cleaning | `H` (Housekeeping) | — |
| Maintenance | `C` | `maintenance` |
| Blocked | `C` | `blocked` |
| Held for return | `O` (Occupied) | `held-for-return` |

**Round-trip:** read `valueCode` from the operational readiness extension when present; otherwise infer from `operationalStatus` only (`U` → Vacant, `H` → Cleaning).

Physical patient presence is **not** encoded on `Location.operationalStatus`; it maps to **Encounter.location** periods (Inpatient Occupancy).

## Inpatient Occupancy → Encounter.location

| Internal | FHIR |
| --- | --- |
| `parent` (Inpatient Record) | `Encounter/{parent}` logical id |
| `service_unit` | `Location/{service_unit}` reference |
| `check_in` | `period.start` (ISO-8601) |
| `check_out` when `left` | `period.end` |

## Cleaning / maintenance → Task

| Internal task kind | `Task.code` | `Task.focus` |
| --- | --- | --- |
| Cleaning | `cleaning` | bed `Location` |
| Maintenance | `maintenance` | bed `Location` |

Optional `Task.encounter` reference when `inpatient_record` is supplied. No live FHIR server or Medplum sync in v1–v2.

`Location.operationalStatus` is exported as a single HL7 **Coding** (`system`, `code`, `display`). Readers also accept legacy `CodeableConcept`-shaped payloads with a `coding` array.

`period.start` / `period.end` on `Encounter.location` use ISO-8601 datetimes with the site timezone offset (from **System Settings → Time Zone**).

## Code module

Python implementation: `healthcare.healthcare.bed_management.bed_fhir` (`export_location_fhir`, `export_encounter_locations_fhir`, `export_bed_task_fhir`, round-trip helpers). Automated tests: `test_bed_fhir.py`.