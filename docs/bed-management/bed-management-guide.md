# Bed Management

This document describes the Bed Management module in Biograph (HealthCentral): operational readiness on inpatient beds, ward visibility, reservations, cleaning, maintenance, transfer approval, discharge barriers, and related audit and reports.

Scope: Bed Management extends **Healthcare Service Unit** and **Inpatient Record**. For baseline admission, occupancy child rows, and transfer mechanics without operational readiness, see DeepWiki **Inpatient Management**. For the service unit tree and `occupancy_status`, see **Service Units and Medical Departments**.

Terminology: `docs/bed-management/GLOSSARY.md`. Detailed requirements: `docs/bed-management/functional-specification-consolidated.md`.

## Relevant source files

- `healthcare/healthcare/bed_management/` — server logic (readiness, reservations, barriers, suitability, transfers, KPIs)
- `healthcare/healthcare/doctype/healthcare_settings/` — policy fields
- `healthcare/healthcare/doctype/healthcare_service_unit/` — bed master data and toolbar
- `healthcare/healthcare/doctype/inpatient_record/` — admit, transfer, discharge integration
- `healthcare/healthcare/page/inpatient_bed_board/` — ward bed board
- `healthcare/healthcare/doctype/bed_reservation/`, `bed_housekeeping_task/`, `bed_maintenance_task/`, `inpatient_transfer_request/`, `patient_transport_request/`
- `healthcare/public/js/bed_management/` — desk client scripts
- `healthcare/hooks.py` — permissions, scheduler jobs, document events

## Architecture overview

Physical occupancy and operational readiness are separate concerns.

| Concept | Source of truth | Field or structure |
| --- | --- | --- |
| Physical occupancy | Active **Inpatient Occupancy** on **Inpatient Record** | **Healthcare Service Unit** `occupancy_status` (Vacant / Occupied) |
| Operational readiness | Bed allocation rules | **Healthcare Service Unit** `operational_readiness` |

Readiness and physical occupancy can diverge. Example: `clear_reserved_operational_state_after_admission` in `bed_reservation.py` sets readiness to Vacant after admit while the patient remains in the bed.

The open allocatable pool is computed in `healthcare/healthcare/bed_management/operational_readiness.py` (see `is_bed_in_open_allocatable_pool`). Admit and transfer bed pickers use this logic and exclude physically occupied beds.

```
┌─────────────────────┐     ┌──────────────────────────┐
│  Inpatient Record   │────►│  Inpatient Occupancy     │
│  admit / transfer   │     │  (physical location)     │
└─────────────────────┘     └──────────────────────────┘
           │                            │
           ▼                            ▼
┌─────────────────────┐     ┌──────────────────────────┐
│ Healthcare Settings │     │ Healthcare Service Unit  │
│ policy              │     │ operational_readiness    │
└─────────────────────┘     └──────────────────────────┘
```

## Operational readiness states

| State | Meaning |
| --- | --- |
| Vacant | No operational hold on the bed; check **occupancy_status** or active **Inpatient Occupancy** before treating the bed as empty (for example after admit clears a reservation, readiness may be Vacant while the patient is still in the bed) |
| Ready for allocation | Turnaround complete; allocatable if settings allow Ready in pool |
| Reserved | **Bed Reservation** holds the bed |
| Cleaning | **Bed Housekeeping Task** in progress |
| Maintenance | **Bed Maintenance Task** active |
| Blocked | Administrative hold (`bed_block.py`) |
| Held for return | Home ward bed during procedure / OT transfer (`procedure_hold.py`) |

Transitions are validated server-side. Overrides log to **Bed Management Override Log** when permitted.

## Healthcare Settings

Open **Healthcare Settings** (OP & IP tab). Bed Management reads **Inpatient Settings**, **Bed Management**, **Discharge Barriers**, **Bed Event Notifications**, and **Bed Override Permissions**.

### Inpatient Settings (discharge)

| Field | Effect |
| --- | --- |
| Allow Discharge Despite Unbilled Healthcare Services | When off, unbilled services can block discharge (`discharge_barriers.py`) |
| Allow Discharge Despite Pending Healthcare Services | When off, incomplete submitted service requests can block discharge |
| Validate Nursing Checklists | Required when mandatory nursing discharge barrier is enabled |

Unbilled and pending-service rules use only these Inpatient fields (no duplicate barrier checkboxes in **Discharge Barriers**).

### Bed Management section (summary)

| Area | Key fields |
| --- | --- |
| Allocatable pool | Restrict Allocatable Beds to Vacant Only |
| Reservations | Enable Bed Reservations, Reservation Grace Period (Hours) |
| Housekeeping | Require Post-Discharge Cleaning, Housekeeping Due Period (Hours) |
| Transfers | Transfer Approval Mode, Transfer Approval Wards, Require Transfer Arrival Confirmation, Require Transfer Reason |
| Transport | Require Transport Arrival Confirmation (Patient Transport Request only) |
| Suitability | Hard-block toggles; catalogue in **Bed Suitability Rule** |
| Capacity | Bed Capacity Warning / Critical Threshold (reports) |

### Discharge Barriers section

| Field | Effect |
| --- | --- |
| Barrier: Mandatory Nursing Tasks | Blocks discharge while mandatory nursing checklist tasks are open |
| Barrier: Patient at Procedure Location | Blocks discharge while patient has active procedure / OT occupancy |

Authorised roles may pass `discharge_barrier_override_reason` on discharge when barriers remain.

Implementation: `healthcare/healthcare/bed_management/discharge_barriers.py`.

## Healthcare Service Unit (bed form)

Leaf inpatient **Healthcare Service Unit** rows carry operational metadata (permlevel 1): category, isolation, gender suitability, operational readiness, reservation fields.

### Bed Management toolbar

`get_bed_management_toolbar` in `bed_block.py` drives desk buttons in `healthcare_service_unit.js`:

| Action | Result |
| --- | --- |
| Start Maintenance | Creates **Bed Maintenance Task**, readiness Maintenance |
| Block Bed | Readiness Blocked with reason |
| Unblock Bed | Returns to Vacant (or configured target) |

Ward **Nursing User** assignments gate block/unblock without requiring permlevel 1 write on metadata.

## Inpatient Bed Board

Desk page **Inpatient Bed Board** (`inpatient_bed_board.js` / `.py`):

- Ward filter with nursing scope (`ward_scope.py`, `inpatient_ward_access.py`)
- Summary counts and bed cards (display may show Occupied when patient is present)
- Pending **Inpatient Transfer Request** worklist when transfer approval is enabled
- Runs reservation expiry on ward load when reservations are enabled

## Workflows

### Admission and transfer

**Inpatient Record** admit and transfer call bed allocation checks (`test_inpatient_bed_allocation.py`, suitability in `bed_suitability.py`). Suitability overrides write **Bed Allocation Audit**.

Inter-ward approval: `transfer_approval.py` and **Inpatient Transfer Request**.

Procedure hold: `procedure_hold.py` sets home bed to **Held for return**.

### Reservations

`bed_reservation.py` — submit sets Reserved; scheduler `expire_due_bed_reservations` in `hooks.py`.

### Housekeeping and maintenance

Post-discharge cleaning: `post_discharge_readiness.py`, `housekeeping_task.py`.

Maintenance from bed form: `bed_maintenance.py`.

### Patient transport

`patient_transport.py` — logistics only; does not change occupancy or readiness. Manual form or API `create_patient_transport`.

### Discharge

`enforce_discharge_barriers` runs before discharge completes. Preview on **Discharge Scheduled** status in inpatient form JS.

## Roles and permissions

Patches add **Housekeeping User**, **Maintenance User**, **Bed Management Administrator**. Permission hooks in `hooks.py` scope housekeeping, maintenance, inpatient records, service units, and transport by ward.

## Reports and audit

| Report | Module |
| --- | --- |
| Bed Operational KPIs | `bed_kpi.py` |
| Bed Occupancy Rate | bed reports under `healthcare/healthcare/report/` |
| Bed Capacity Planning | `bed_capacity.py` |

Audit DocTypes include **Bed Operational Status History**, **Bed Allocation Audit**, **Bed Reservation Audit**, **Bed Attribute History**, **Bed Management Override Log**, **Inpatient Transfer History**.

## Notifications

`bed_event_notifications.py` — configured in **Bed Event Notification Setting**; scheduler processes expired reservations and notifications.

## Out of scope in this release

- Live FHIR sync to external servers (`bed_fhir.py` is export/test helpers). See `docs/adr/0002-bed-management-fhir-mapping.md`.
- Automatic **Patient Transport Request** on every clinical transfer.

## Related DeepWiki pages

- Inpatient Management — baseline IPD lifecycle
- Service Units and Medical Departments — facility tree and occupancy_status
- System Configuration and Settings — Healthcare Settings overview