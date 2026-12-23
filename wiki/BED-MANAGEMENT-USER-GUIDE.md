# Bed Management - User Guide

## Introduction

Bed Management helps your facility track **which beds are available for patients**, manage cleaning and maintenance, hold beds for planned admissions, approve inter-ward transfers, and complete safe discharges. It extends standard inpatient workflows in HealthCentral (Biograph) without replacing **Inpatient Record** admit, transfer, and discharge.

**Physical occupancy** (whether a patient is in the bed) and **operational readiness** (whether the bed may be allocated) are separate. A bed can show **Vacant** readiness while a patient is still documented in the bed until housekeeping completes turnover, or readiness may clear a reservation while occupancy still shows the admitted patient. Always check **Inpatient Record** / **Inpatient Occupancy** when you need to know who is in a bed.

This guide covers:

- Understanding operational readiness and the bed board
- Admitting and transferring patients to the right bed
- Bed reservations, cleaning, maintenance, and blocking
- Transfer approval and patient transport
- Discharge and discharge barriers
- Troubleshooting common messages

For standard inpatient scheduling and occupancy mechanics without Bed Management, see **Inpatient Management** in the platform documentation.

---

## Quick Start

### Main entry points

| Entry point | What you use it for |
|-------------|---------------------|
| **Inpatient Bed Board** | Ward map, bed status at a glance, pending transfer approvals |
| **Inpatient Record** | Admit, transfer, discharge (with Bed Management checks) |
| **Healthcare Service Unit** | Open a specific bed; maintenance, block, unblock |
| **Healthcare Settings** | Turn features on or off (reservations, cleaning, transfer approval, barriers) |
| **Bed Reservation** | Hold a bed before admission |
| **Bed Housekeeping Task** / **Bed Maintenance Task** | Track cleaning and repairs |
| **Inpatient Transfer Request** | Approve or reject inter-ward transfers when approval mode is on |
| **Patient Transport Request** | Logistics moves (for example to imaging); does not change bed occupancy |

### Roles (typical)

| Role | Common tasks |
|------|----------------|
| **Healthcare Administrator** | Settings, overrides, bed metadata |
| **Nursing User** | Bed board, admit/transfer/discharge, housekeeping, block/unblock in ward |
| **Physician** | View board; discharge with barrier override when permitted |
| **Bed Management Administrator** | Policies, overrides, reports |

Your site may use different role names; permissions follow ward assignment and **Bed Override Permission** settings.

---

## Operational readiness and occupancy

### Two concepts on every bed

| Concept | Where you see it | Meaning |
|---------|------------------|---------|
| **Occupancy Status** | **Healthcare Service Unit** | **Vacant** or **Occupied** — physical presence |
| **Operational Readiness** | **Healthcare Service Unit** | Whether the bed is offered for **new** allocation |

### Operational readiness states

| State | Meaning |
|-------|---------|
| **Vacant** | No operational hold; may be allocatable if not physically occupied and settings allow |
| **Ready for allocation** | Turnaround complete; may be allocatable unless settings restrict to Vacant only |
| **Reserved** | Held for a planned admission (**Bed Reservation**) |
| **Cleaning** | Housekeeping in progress after discharge or manual task |
| **Maintenance** | Active **Bed Maintenance Task** |
| **Blocked** | Administrative hold (meetings, infection control, etc.) |
| **Held for return** | Home ward bed while patient is at procedure or OT (**For Procedure** transfer) |

### Open allocatable pool

When you **Admit** or **Transfer**, the bed picker lists only beds in the **open allocatable pool**: active leaf beds that are not occupied by another patient, not blocked in a protected state (except your patient’s own reservation where rules allow), and with readiness **Vacant** or **Ready** (unless **Restrict Allocatable Beds to Vacant Only** is enabled).

The **Inpatient Bed Board** uses the same rules for what counts as available.

---

## Inpatient Bed Board

### Open the board

1. From the desk, open **Inpatient Bed Board** (Healthcare module).
2. Select a **ward** or all wards in your scope.
3. Review summary counts and bed cards; the page refreshes about every 60 seconds.

### Read bed cards

- Cards link to **Healthcare Service Unit** and, when permitted, **Inpatient Record**.
- Display may show **Occupied** when a patient is in the bed even if readiness still shows **Vacant** or **Ready** until turnover completes.
- Icons or labels may show **Reserved**, **Cleaning**, **Maintenance**, **Blocked**, **Held for return**, discharge scheduled, or reservation window.
- Patient names may be masked if your ward scope does not allow chart access.

### Pending transfers

When **Transfer Approval Mode** is not **Off**, the board lists pending **Inpatient Transfer Request** rows. You can **Approve**, **Reject**, **Confirm Arrival** (if required), or **Cancel** from the board or from **Inpatient Record**.

### Reservations on the board

When **Enable Bed Reservations** is on, loading a ward runs due reservation expiry so reserved beds reflect current state.

---

## Admitting a patient to a bed

### Step 1: Open the inpatient stay

1. Navigate to **Healthcare > Inpatient Record** (create or open the patient’s stay).
2. Ensure status allows admission (for example **Admission Scheduled**).

### Step 2: Start admit

1. Click **Admit** (or use the admit dialog from your workflow).
2. The system opens bed selection using the **open allocatable pool**.

### Step 3: Select a bed

1. Choose **Healthcare Service Unit** (bed) from the list or map.
2. If the patient has a **Bed Reservation** for a bed, that bed may appear when rules allow their reservation.

### Step 4: Suitability checks

The system may show **warnings** or **hard blocks** based on **Bed Suitability Rule** and **Healthcare Settings** (for example gender, isolation, care level).

- **Warning**: You may proceed with an override reason if your role is allowed (logged in **Bed Allocation Audit**).
- **Hard block**: You cannot override. Choose another bed that passes suitability, or change bed metadata / rules if policy allows (admin).

### Step 5: Confirm

1. Complete admission time and any required fields.
2. Submit or save per your process.

**Result**: **Inpatient Occupancy** records the patient in the bed; **Occupancy Status** becomes **Occupied**; readiness updates per server rules (for example reservation cleared, cleaning not started until discharge).

---

## Transferring a patient

### Standard transfer

1. Open **Inpatient Record** for the admitted patient.
2. Click **Transfer** (or equivalent).
3. Select **destination bed** from the allocatable pool.
4. Enter transfer time; provide **transfer reason** if **Require Transfer Reason** is on.
5. Resolve suitability **warnings** with an override reason if needed; **hard blocks** require a different bed (same as admission).
6. Confirm transfer.

### Inter-ward transfer approval

When **Transfer Approval Mode** applies to the move:

1. Submitting the transfer creates **Inpatient Transfer Request** in **Pending Approval** state.
2. An approver uses **Inpatient Bed Board** or **Inpatient Record** to **Approve** or **Reject**.
3. Until approved, the move does not complete per policy.

Configure **Transfer Approval Wards** and mode in **Healthcare Settings**.

### Arrival confirmation

When **Require Transfer Arrival Confirmation** is on:

1. If **Transfer Approval Mode** requires approval, wait for **Approve** first. If approval is **Off**, the transfer request goes directly to **Pending Arrival** (do not wait for an approval step that will not happen).
2. Destination staff use **Confirm Arrival** on the transfer request or inpatient form.
3. Occupancy completes at destination when confirmed.

### Transfer for procedure (procedure hold)

For **For Procedure** transfers:

1. Patient goes to procedure or OT bed/location.
2. **Home ward** bed may move to **Held for return**.
3. Discharge from procedure location and return to home bed follow server rules for the hold.
4. **Discharge barriers** may block discharge while **Patient at Procedure Location** is enabled.

---

## Bed reservations

Enable in **Healthcare Settings**: **Enable Bed Reservations**, **Reservation Grace Period (Hours)**.

### Create a reservation

1. Navigate to **Healthcare > Bed Reservation**.
2. Click **+ Add Bed Reservation**.
3. Set **Patient**, **Healthcare Service Unit** (bed), and **expected admission** date/time.
4. Submit.

**Result**: Bed **operational readiness** becomes **Reserved**; audit row is written.

### Overlapping reservations

Overlapping reservations on the same bed are normally **blocked**. Users with **reservation overlap override** permission may proceed with a documented reason.

### Admission against a reservation

When the patient is admitted to the reserved bed, linked reservations complete per server rules and readiness updates.

### Expiry

A scheduled job and bed board refresh expire reservations past expected admission plus **grace period**. Expired beds return to allocatable state. **Reservation Expired** alerts may fire when notification rows are configured.

### Cancel or release

Use **Bed Reservation** cancel/release actions where your process allows.

---

## Housekeeping and maintenance

### After discharge (automatic cleaning)

When **Require Post-Discharge Cleaning** is on:

1. **Discharge** completes patient checkout.
2. Bed **operational readiness** becomes **Cleaning**.
3. The system creates a **Bed Housekeeping Task** in **Open** status.
4. **Housekeeping User** (or nursing staff with assign permission) uses **Assign to Me** or **Assign Worker** on the task → **Assigned**.
5. **Start Cleaning** → **In Progress**.
6. **Complete Cleaning** → **Pending Verification** (the bed stays **Cleaning** until a verifier approves).
7. **Nursing User** or **Healthcare Administrator** uses **Verify Bed Ready** → task **Completed**; readiness becomes **Vacant** or **Ready for allocation** per **Healthcare Settings**.

While status is **Pending Verification**, a verifier may use **Request Re-clean** to send the task back to **In Progress**.

**Cancel Task** cancels the housekeeping work but **does not** release the bed to allocatable readiness; the bed remains **Cleaning** until cleaning is completed and verified, or waived per your hospital policy.

**Housekeeping Due Period (Hours)** drives overdue indicators on lists and the scheduler.

### Maintenance from the bed form

1. Open the leaf **Healthcare Service Unit** (bed).
2. On refresh, use **Start Maintenance** on the Bed Management toolbar (if shown).
3. System creates **Bed Maintenance Task** in **Open** and sets readiness **Maintenance**.
4. **Maintenance User** uses **Assign to Me** or **Assign Worker** (optional), then **Begin Work** → **In Progress**.
5. **Complete Maintenance Work** → **Pending Return to Service** (bed stays **Maintenance** until return is confirmed).
6. **Nursing User** or **Healthcare Administrator** uses **Confirm Return to Service** → task **Completed**; readiness returns to **Vacant** or **Ready for allocation** per **Healthcare Settings**.

### Block and unblock (administrative)

| Action | When to use |
|--------|-------------|
| **Block Bed** | Short-term hold without a maintenance task (infection, equipment, admin) |
| **Unblock Bed** | Release hold with reason |

Typically **Nursing User** assigned to the ward, or **Healthcare Administrator** / **Bed Management Administrator**.

Blocking is separate from **Cleaning** and **Maintenance** tasks.

---

## Discharging a patient

### Discharge scheduled

**Discharge Scheduled** keeps the patient in the bed until **Discharge** runs. The inpatient form may **preview discharge barriers** (unbilled services, pending services, nursing tasks, patient at procedure) before final discharge.

### Run discharge

1. Open **Inpatient Record**.
2. Click **Discharge** (when status allows).
3. If barriers appear, resolve them or enter an **override reason** when prompted, if your role may override.

### What happens to the bed

- **Inpatient Occupancy** checks out.
- **Occupancy Status** becomes **Vacant** when no patient remains.
- Readiness becomes **Cleaning** (if post-discharge cleaning required) or **Vacant** / **Ready** per settings.
- **Bed Housekeeping Task** may be created automatically.

### Discharge barrier sources

| Barrier | Controlled by |
|---------|----------------|
| Unbilled healthcare services | **Inpatient Settings** — Allow Discharge Despite Unbilled… |
| Pending (incomplete) services | **Inpatient Settings** — Allow Discharge Despite Pending… |
| Mandatory nursing tasks | **Inpatient Settings** — Validate Nursing Checklists |
| Patient at procedure location | **Discharge Barriers** — Barrier: Patient at Procedure Location |

Authorised roles (for example Healthcare Administrator, Physician) may discharge with override reason when barriers remain.

---

## Patient transport (logistics)

**Patient Transport Request** tracks moving the patient between locations (for example ward to radiology). It does **not** change **Inpatient Occupancy** or bed readiness.

### Create transport

1. **Healthcare > Patient Transport Request** → **+ Add**.
2. Set **Movement Context**, patient, **Inpatient Record**, origin, and destination.
3. On the form, use **Start Transport** → **In Transit**, then **Mark Transport Complete** → **Transport Complete**.
4. When **Require Transport Arrival Confirmation** is enabled on **Healthcare Settings**, use **Confirm Arrival** → **Arrival Confirmed**.

Transport is **not** created automatically on every clinical transfer on current releases; create manually when needed.

---

## Configuration essentials (Healthcare Settings)

Open **Healthcare Settings**, **OP & IP** tab.

### Bed Management (summary)

| Area | Key fields |
|------|------------|
| Allocatable pool | **Restrict Allocatable Beds to Vacant Only** |
| Reservations | **Enable Bed Reservations**, **Reservation Grace Period (Hours)** |
| Housekeeping | **Require Post-Discharge Cleaning**, **Housekeeping Due Period (Hours)** |
| Transfers | **Transfer Approval Mode**, **Transfer Approval Wards**, **Require Transfer Arrival Confirmation**, **Require Transfer Reason** |
| Transport | **Require Transport Arrival Confirmation** |
| Suitability | Hard-block toggles; details in **Bed Suitability Rule** |
| Capacity planning | **Bed Capacity Planning** report (warning/critical thresholds when present on Healthcare Settings; otherwise defaults) |

### Notifications

Where **Bed Event Notification Setting** rows are configured on **Healthcare Settings**, the site can send in-app or email alerts for events such as reservation expired, cleaning assigned, and maintenance assigned. Which events fire on your site depends on configuration and the installed release.

### Overrides

**Bed Override Permission** defines which roles may override readiness, reservation overlap, suitability, and related checks. Successful overrides log to **Bed Management Override Log**.

---

## Reports and audit

| Report / log | Use |
|--------------|-----|
| **Bed Operational KPIs** | Operational metrics for beds |
| **Bed Occupancy Rate** | Occupancy reporting |
| **Bed Capacity Planning** | Capacity against thresholds |
| **Bed Operational Status History** | Readiness changes over time |
| **Bed Allocation Audit** | Suitability overrides at admit/transfer |
| **Bed Management Override Log** | Policy overrides |

---

## Tips and best practices

### For ward nurses

1. **Start on the bed board** each shift to see cleaning, reserved, and blocked beds before new admissions.
2. After housekeeping **Complete Cleaning**, **Verify Bed Ready** when tasks are **Pending Verification** so readiness returns to allocatable states.
3. **Use block bed** for short admin holds; use **maintenance** when work is tracked with a task.

### For bed management / admin

1. **Configure transfer approval** only for wards that need it; use **Transfer Approval Wards** to limit scope.
2. **Set grace period** on reservations to match how long you hold beds after expected admission.
3. **Review override log** periodically for training and compliance.

### For safe discharge

1. **Schedule discharge** early so barriers surface before the patient leaves.
2. **Resolve billing and nursing barriers** before override unless policy allows documented override.
3. **Confirm procedure patients** have returned or been cleared per barrier settings.

---

## Troubleshooting

### "Bed is not in the open allocatable pool"

**Cause**: Readiness is Reserved, Cleaning, Maintenance, Blocked, or Held for return; or bed is physically occupied; or settings exclude **Ready** beds.

**Solution**:

1. Open **Healthcare Service Unit** and check **Operational Readiness** and **Occupancy Status**.
2. Complete housekeeping/maintenance, unblock bed, or wait for reservation expiry/release.
3. Pick another bed.

### "Suitability check failed" — warning at admit or transfer

**Cause**: Patient attributes conflict with **Bed Suitability Rule** (gender, isolation, care level, etc.), but the rule is a **warning** (not a hard block).

**Solution**:

1. Choose a more suitable bed, or  
2. If authorised, supply a **suitability override reason** and proceed (recorded in **Bed Allocation Audit**).

### "Bed Suitability Blocked" — hard block at admit or transfer

**Cause**: A **hard block** rule applies. The system does not accept a suitability override for hard blocks.

**Solution**: Select a different bed that matches the rules, or ask an administrator to review **Bed Suitability Rule** / bed metadata if the block is incorrect.

### "Discharge blocked" — unbilled or pending services

**Cause**: **Inpatient Settings** disallow discharge while services remain unbilled or incomplete.

**Solution**:

1. Bill or complete services, or  
2. Enable allow flags in settings (admin), or  
3. Discharge with an **override reason** if your role allows.

### "Discharge blocked" — mandatory nursing tasks

**Cause**: Open mandatory nursing checklist tasks.

**Solution**: Complete tasks or use authorised discharge override.

### "Transfer pending approval"

**Cause**: **Transfer Approval Mode** requires **Inpatient Transfer Request** approval.

**Solution**: Approver acts on **Inpatient Bed Board** or transfer request; or cancel and replan.

### Reserved bed still shows patient after admit

**Cause**: Readiness may reset to **Vacant** while **Occupancy Status** remains **Occupied** until discharge turnover.

**Solution**: Use **Inpatient Record** for who is in the bed; use readiness for whether to allocate the **next** patient.

---

## Related Features

- **Inpatient Management** — scheduling, occupancy child table, standard ADT without operational readiness
- **Service Units and Medical Departments** — bed tree, ward structure, occupancy status
- **Therapy Plan / Therapy Session** — rehabilitation scheduling (separate from bed readiness)
- **[Block-Based Appointment Booking](BLOCK-APPOINTMENT-BOOKING-USAGE.md)** — OPD scheduling (separate from inpatient beds)

---

## Version Information

- **Module**: Healthcare Bed Management (Biograph / HealthCentral)
- **Target line**: Healthcare 16.x / Frappe 16.x (site version may vary)
- **Last updated**: December 2026
- **Audience**: Trial and production users with Bed Management enabled on **Healthcare Settings**

For implementers: functional specification and traceability live in the HealthCentral repository under `docs/bed-management/` (technical reference, not this user guide).