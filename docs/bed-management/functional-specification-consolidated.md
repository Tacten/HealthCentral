# HealthCentral Bed Management — Consolidated Functional Specification

**Document type:** Level 4 functional specification (consolidated).  
**Platform:** Frappe Framework / ERPNext v16, Healthcare — Inpatient Management.  
**Branch baseline:** `health-central-v16`.  
**Status:** **Version 1.0** — functional decisions finalized (BA). FHIR mapping (**U-11**) — [ADR 0002](../adr/0002-bed-management-fhir-mapping.md).  
**Issue tracker:** **GitHub Issues** on `Tacten/HealthCentral` — see `docs/agents/issue-tracker.md` and delivery epic [#328](https://github.com/Tacten/HealthCentral/issues/328).

## 1. Purpose and scope

This specification defines Bed Management behaviour for HealthCentral v16 across **Phase 1 (core)**, **Phase 2 (operations)**, and **Phase 3 (intelligence)**. It:

- Preserves the Level 2 PRD requirement IDs (**BED-001–BED-165**, **NFR-001–NFR-013**, business rules).
- Incorporates Level 3 functional detail and acceptance themes (**BM-US-001–072**) where validated.
- Locks in **agreed grooming decisions** (see [requirements-refinement-addendum.md](./requirements-refinement-addendum.md) and [ADR 0001](../adr/0001-bed-management-dual-layer-status.md)).
- Distinguishes **existing** product behaviour from **enhancements** and **new** capabilities.
- All grooming and open-question outcomes are **final** in §16.

Original Level 2 and Level 3 Word documents are **unchanged**. This file is the new consolidated baseline for review.

### 1.1 Out of scope for this document

- Development tickets or sprint planning (use `/to-tickets`; tracker: GitHub Issues).
- Live FHIR/Medplum synchronisation (design gate only; see §15).
- **BED-140** advanced predictive forecasting and **BED-150** advanced overdue escalation (remain **Future** per Level 2 unless Product promotes them).
- Frappe Studio application UX (backend must remain authoritative; Studio is a future presentation layer per **BR-14**).

---

## 2. Source documents and precedence

| Source | Role |
| --- | --- |
| Level 2 PRD (`Bed management.docx`) | Requirement IDs, classifications, objectives, KPI list |
| Level 3 spec (`Bed management (1).docx`) | Epics, user stories, detailed acceptance criteria, proposed DocTypes, role matrix |
| [GLOSSARY.md](./GLOSSARY.md) | Canonical terminology |
| [requirements-refinement-addendum.md](./requirements-refinement-addendum.md) | Agreed grooming decisions (Rounds 1–3) |
| [ADR 0001](../adr/0001-bed-management-dual-layer-status.md) | Dual-layer status architecture |
| [ADR 0002](../adr/0002-bed-management-fhir-mapping.md) | FHIR resource mapping (U-11) |
| [traceability-register.md](./traceability-register.md) | Master traceability (U-12) |
| [docs/agents/issue-tracker.md](../agents/issue-tracker.md) | GitHub Issues workflow (U-13) |
| HealthCentral codebase | As-is validation |

**Precedence when sources conflict:**

1. **Agreed grooming decisions** and **ADR 0001** override ambiguous Level 3 wording.
2. **Level 2** remains the requirement ID source of truth for scope classification.
3. **Level 3** acceptance criteria apply where they do not conflict with (1) and (2).
4. Where Level 3 acceptance text was **copy-pasted incorrectly** (known in BM-US-042, BM-US-047, BM-US-050, and some report stories), this spec uses the **story intent and BED traceability**, not the erroneous bullet text.

---

## 3. Document reconciliation (gaps and conflicts)

### 3.1 Level 2 hygiene (unchanged in source PRD)

| Issue | Action for implementers |
| --- | --- |
| Duplicate Section 5.17 (BED-161–165 repeated) | Treat one block as authoritative; dedupe in traceability tools |
| **BED-166** missing in L2 numbering (jump 165 → 167) | **BED-166 (New)** = Inpatient workspace entry + ward-default board (**BM-US-072**); substantive gap vs BED-054–067 — **final** in consolidated baseline (see §16 U-10) |
| Section numbering typos (e.g. 5.125.12) | No functional impact |
| **BED-167–169** (ward nursing access) appear in L2 §5.17 | Map to grooming + BM-US-071; not in L3’s “165 requirements” count |

### 3.2 Level 3 vs grooming / ADR

| Topic | Level 3 position | Consolidated position (agreed) |
| --- | --- | --- |
| Operational status (§7) | Illustrative Vacant/Occupied-centric lifecycle | **Dual layer:** physical occupancy + operational readiness; **Held for return**; see ADR 0001 |
| Suitability (BM-US-015) | Mandatory rules block | **Default warn + override**; per-rule hard block configurable |
| Transfer approval (BM-US-021) | Disabled / all wards / selected wards | **Disabled by default**; when on, **destination ward** approvers; approval ≠ physical arrival |
| Transport (BM-E12) | “Decision required” | **Phase 2 integrated** with bed movements (**U-08 final**); transport complete ≠ occupancy change |
| Post-discharge cleaning | Initiate after discharge | **Healthcare Settings** global skip allowed even with housekeeping |
| Concurrency | Technical validation needed | **First wins**; row-level protection aligned with Emergency pattern |
| Ward scope | Proposed BM-US-071/072 | **Extend WardScope** + User Permission on Healthcare Service Unit; backend enforcement everywhere |

### 3.3 Level 3 detail retained (not fully spelled out in Level 2)

- **BM-US-071:** Ward assignment as scope control separate from role permissions.
- **BM-US-072:** Inpatient workspace entry point and ward-default Bed Board view.
- **BM-US-019/021:** Receiving-ward **confirmation of physical arrival** distinct from approval (when policy enabled).
- **Section 14:** Expanded role matrix (Maintenance Manager/User, Auditor, Report Manager). **Housekeeping User** agreed in v1.0 (U-07) after role review.
- **Proposed DocTypes** (§6): Bed Reservation, Bed Status History, Bed Cleaning Task, Bed Maintenance Request, Patient Transport Request — **hypotheses** pending technical reuse review.

### 3.4 Known Level 3 quality defects (do not implement literally)

Several stories reuse unrelated acceptance bullets (e.g. BM-US-042 maintenance completion criteria copied from allocation confirmation). Engineering must use **BED IDs + story titles + this spec**, not erroneous duplicate bullets.

---

## 4. Architecture and domain model

### 4.1 Dual-layer model (mandatory)

| Layer | Meaning | Primary persistence (conceptual) |
| --- | --- | --- |
| **Physical occupancy** | Where the patient is on the stay (present, away at procedure, etc.) | Inpatient Occupancy child rows; current location derivation |
| **Operational readiness** | Whether the bed may be offered in the **open allocatable pool** | New or extended operational state on bed/service unit + workflow records |

**Glossary:** See [GLOSSARY.md](./GLOSSARY.md) for Allocatable, Protected bed, Held for return, Reserved, Cleaning, Maintenance, Blocked, Ready, Vacant.

### 4.2 Allocatable vs protected

- **Allocatable:** Only states in hospital-configured set (typically **Vacant** and/or **Ready for allocation**).
- **Protected:** **Reserved**, **Held for return** — not in open pool; tied to patient or reservation window.
- **Non-allocatable:** Cleaning, Maintenance, Blocked, deactivated beds, physically occupied beds.

### 4.3 Physical “patient present” vs operational

While a patient is **physically in a bed**, operational readiness may still be “occupied” from a reporting perspective, but the design must **not** conflate **Held for return** (patient away) with **Vacant** or with **patient present**.

### 4.4 Authoritative backend

All bed board and future Studio actions call the **same** validations and document controllers as Frappe Desk (**BED-067**, **BR-14**, grooming Q21). No UI-only enforcement (**NFR-013**, BM-US-027).

### 4.5 FHIR design gate

Bed Management **workflows do not depend on FHIR**. The internal data model must stay **FHIR-compatible** per **BED-161–165** and **NFR-010**. Before shipping new bed-related schema, align fields with **[ADR 0002](../adr/0002-bed-management-fhir-mapping.md)** (U-11). Live Medplum synchronisation remains **out of scope** for v1–v2.

### 4.6 Operational readiness states (agreed — U-01)

| State | Purpose |
| --- | --- |
| **Vacant** | No patient physically present; bed may be allocatable if configured |
| **Ready for allocation** | Turnaround complete (including cleaning when required); may be allocatable if configured |
| **Reserved** | Protected hold for planned admission / window |
| **Cleaning** | Housekeeping in progress after release or manual start |
| **Maintenance** | Tracked maintenance workflow active |
| **Blocked** | Administrative or clinical hold **without** maintenance task |
| **Held for return** | Home bed protected while patient at procedure/OT unit |

**Physical occupancy** is derived from **active Inpatient Occupancy** (who is where on the stay). It is not an eighth operational select value. When the patient is **physically present** at the bed, the bed is **not allocatable** to others regardless of operational label. **Held for return** applies when the patient is **away** but the home bed remains protected.

Maintenance and Blocked use **different workflows** (U-01): maintenance has start, expected completion, completion, and return-to-service; blocked is a lighter administrative/clinical hold with reason and audit.

### 4.7 Allocatable pool (agreed — U-02)

- **Default allocatable operational states:** Vacant **and** Ready for allocation.
- **Healthcare Settings:** hospitals may restrict allocatable states to **Vacant only**.
- **Never in open pool:** Reserved, Held for return, Cleaning, Maintenance, Blocked, deactivated beds, beds with conflicting active occupancy, beds with patient physically present.

### 4.8 Status transition matrix (agreed — U-01)

Transitions are allowed only through authorised backend workflows. Invalid transitions are rejected with an auditable error.

| From | To | Typical trigger | Roles authorised (minimum) |
| --- | --- | --- | --- |
| Vacant / Ready | Reserved | Create reservation | Admission/bed coordinator roles with reservation permission |
| Reserved | Vacant / Ready | Cancel, expiry (no linked admission), manual release | Reservation owner roles; system job for expiry |
| Reserved | (Admit linked patient) | Admit workflow converts hold to occupancy | Admit permission; revalidate no overlap |
| Vacant / Ready | Cleaning | Discharge completed and cleaning required; or manual start | System on discharge; housekeeping initiation permission |
| Cleaning | Ready / Vacant | Cleaning complete + verification; or skip per settings | Housekeeping User; verifier role if configured |
| Vacant / Ready | Maintenance | Start maintenance request | Maintenance Manager/User or bed admin permission |
| Maintenance | Ready / Vacant | Maintenance complete + return-to-service confirmation | Maintenance Manager or bed admin permission |
| Vacant / Ready | Blocked | Administrative/clinical block | Bed admin or delegated clinical ops permission |
| Blocked | Vacant / Ready | Unblock with reason | Same as block |
| Vacant / Ready | Held for return | Procedure/OT movement from home bed | Transfer/procedure permission |
| Held for return | Vacant / Ready | Patient returned to other bed (release hold) | Transfer permission + audit |
| Held for return | (patient at home bed) | Return to home bed | Transfer/procedure permission |
| Vacant / Ready | (physical occupancy) | Admit or transfer in | Admit/transfer permission; concurrency check |

**Overrides** (reservation overlap, suitability, status override): separate permission, mandatory reason, audit trail.

### 4.9 Healthcare Settings keys (agreed decisions)

| Setting | Purpose | Default (proposed) |
| --- | --- | --- |
| Allocatable operational states | Open pool for admit/transfer | Vacant, Ready for allocation |
| Post-discharge cleaning required | Skip vs Cleaning state after discharge | Hospital-defined |
| Bed reservation enabled | Reservation feature | Off until enabled |
| Reservation grace (hours) | Expiry after expected admission | **4 hours** (configurable) |
| Transfer approval mode | Off / selected wards / all inter-ward | **Off** |
| Require transfer arrival confirmation | Separate from approval | Off; when on, destination Nursing User confirms |

---

## 5. As-is implementation (HealthCentral v16)

| Capability | As-is | Classification |
| --- | --- | --- |
| Healthcare Service Unit hierarchy | Nested set; inpatient flag from type | Existing |
| `occupancy_status` Vacant/Occupied | On bed units only | Existing (to be migrated) |
| Schedule admission | Does not occupy bed | Existing |
| Admit / transfer / discharge | Inpatient Record controllers | Existing |
| Inpatient Occupancy history | check_in/out; `transferred_for_procedure` | Existing |
| Vacancy check on transfer | Cached status; no `for_update` on inpatient path | Existing (enhance per BED-017) |
| Emergency bed assign | Uses `for_update` | Prior art for concurrency |
| OT/procedure transfer | Separate path; home bed may stay Occupied incorrectly | Existing (enhance per grooming) |
| Discharge | Sets bed Vacant immediately | Existing (enhance per BED-075) |
| Tree view + Bed Occupancy Rate + chart | Present | Existing |
| WardScope | Nursing chart APIs + User Permission | Partial (extend per BED-167–169) |
| Reservation, cleaning, maintenance, transport, bed board | Absent | New |

---

## 6. Cross-cutting business rules

Rules **BR-01–BR-14** from Level 2/3 apply, plus grooming:

| ID | Rule |
| --- | --- |
| BR-01 | Do not allocate occupied, reserved (conflict), cleaning, maintenance, blocked, deactivated, or otherwise unavailable beds. |
| BR-02 | Track physical occupancy and operational readiness separately. |
| BR-03 | Admission Scheduled ≠ bed allocated. |
| BR-04 | Admit workflow remains authority for active occupancy unless Product replaces it. |
| BR-05 | Normal transfer closes source occupancy; creates destination occupancy. |
| BR-06 | Procedure movement retains home bed context; distinct from normal transfer. |
| BR-07 | Discharge closes occupancy; then readiness path per settings. |
| BR-08 | No premature availability during cleaning/maintenance. |
| BR-09 | Status override requires permission + reason. |
| BR-10 | Timestamp and user on material changes. |
| BR-11–12 | Report and forecast definitions explicit. |
| BR-13–14 | FHIR and Desk-first architecture. |
| BR-G1 | First concurrent allocation wins; second fails with clear error. |
| BR-G2 | Reservation overlap forbidden; override = permission + reason + audit. |
| BR-G3 | Expired reservation auto-releases only if no linked active admission/allocation. |
| BR-G4 | Held for return: default return to home bed; reassignment releases hold + audit. |
| BR-G5 | Deactivated beds excluded from pool and capacity denominator; active stays unaffected. |
| BR-G6 | Bed turnaround ≠ cleaning duration (distinct timestamps). |

---

## 7. Phase 1 — Core functional requirements

### 7.1 Bed and ward configuration (BM-E01)

| BED ID | Class | Requirement summary | Validations / exceptions | Acceptance highlights |
| --- | --- | --- | --- | --- |
| BED-001–004, 008 | Existing | Hierarchy hospital→block→ward→room→bed; inpatient capability | Valid parent; no circular nested set; group vs bed rules | BM-US-001; regression on tree |
| BED-005, 007 | Enhancement | Activate/deactivate; operational metadata | Cannot deactivate if active occupancy, live reservation, or blocking task without policy | BM-US-002; BR-G5 |
| BED-006 | New | Bed attributes (category, isolation, gender suitability, etc.) | Attribute list **open** until Product approves fields; history immutable | BM-US-003 |

**Permissions:** Healthcare Administrator configures structure and attributes.

---

### 7.2 Bed availability and status (BM-E02)

| BED ID | Class | Requirement summary | Validations / exceptions | Acceptance highlights |
| --- | --- | --- | --- | --- |
| BED-009, 010 | Existing | Show occupancy; update on admit/transfer/discharge | Occupant from active Inpatient Occupancy, not duplicate field | BM-US-004 |
| BED-011, 014 | Enhancement | Block unavailable beds; show reason | Backend revalidates on submit; no PHI in reason to unauthorised users | BM-US-005 |
| BED-012, 013, 015 | New | Extended operational statuses; separate readiness; controlled transitions | Transition matrix §4.8 (U-01) | BM-US-006; ADR 0001 |
| BED-016, 017 | Enhancement | Status history; concurrency | Append history; transaction/locking strategy documented | BM-US-007; BR-G1 |
| BED-018 | Enhancement | Filters ward/dept/category/status | Respect ward scope on results | BM-US-008 |

**Exception scenarios:**

- User selects bed in UI; bed becomes unavailable before submit → reject with message; no partial occupancy.
- Invalid transition (e.g. Cleaning → Reserved) → reject with matrix reference.

---

### 7.3 Reservation and admission planning (BM-E03)

| BED ID | Class | Requirement summary | Validations / exceptions | Acceptance highlights |
| --- | --- | --- | --- | --- |
| BED-019, 020 | New | Reserve bed; link patient/admission | No Inpatient Occupancy on reserve alone | BM-US-009 |
| BED-021, 022, 026 | New / Enh. | Timing; distinguish reserved vs occupied; upcoming list | Timezone consistent with site | BM-US-010 |
| BED-023 | New | No overlapping reservations/allocations | Override: permission + reason + audit | BM-US-011; BR-G2 |
| BED-024, 025 | New | Amend/cancel; expiry | Auto-expire per policy; **no expire if active admission linked** | BM-US-012; BR-G3 |

**Reservation policy (U-03):** Configurable grace (default 4 h); auto-release only if no linked admission/allocation; audited override/extension — see §16.3.

---

### 7.4 Bed allocation (BM-E04)

| BED ID | Class | Requirement summary | Validations / exceptions | Acceptance highlights |
| --- | --- | --- | --- | --- |
| BED-027–030 | Existing | Allocate on Admit; validate; link IP record | Schedule alone does not occupy | BM-US-013 |
| BED-031, 032 | Enhancement | Timestamps; show occupant | PHI per patient permissions | BM-US-014 |
| BED-033, 096–097 | New | Suitability evaluation | Default **warn + override**; configurable hard block | BM-US-015; BR-G suits |
| BED-034, 035 | Enhancement | Confirm dialog; one active ward bed | Duplicate active assignment rejected | BM-US-016 |
| BED-036, 159 | Enhancement | Allocation audit; override permissions | Append-only audit trail | BM-US-017 |

---

### 7.5 Patient transfer (BM-E05)

| BED ID | Class | Requirement summary | Validations / exceptions | Acceptance highlights |
| --- | --- | --- | --- | --- |
| BED-037, 038 | Existing | Transfer between beds; validate destination | Destination not same as source unless supported | BM-US-018 |
| BED-039, 040 | Existing | Close source; open destination | Atomic operation; failure leaves source active | BM-US-019 |
| BED-041–043 | Enhancement | History; reason; timestamps | Reason mandatory when configured | BM-US-020 |
| BED-044, 045 | New | Transfer approval queue | **Off by default**; destination ward approvers; approval ≠ arrival | BM-US-021 |
| BED-046 | Enhancement | Transfer audit | Same audit principles as allocation | BM-US-022 |

**Workflow (consolidated):**

1. Initiate transfer with reason and destination.
2. If approval enabled: destination ward queue → approve/reject (reject keeps source occupancy).
3. **Physical completion:** receiving ward user confirms arrival when policy requires; revalidate destination availability.
4. Complete: close source, create destination in one consistent transaction.

**Transfer policy (U-04):** Approval off by default; when enabled — selected wards or all inter-ward; approval ≠ arrival confirmation — see §16.4. No emergency break-glass in v1.

---

### 7.6 OT and procedure movement (BM-E06)

| BED ID | Class | Requirement summary | Validations / exceptions | Acceptance highlights |
| --- | --- | --- | --- | --- |
| BED-047–049 | Existing | Procedure path; retain original bed ref | Distinct from normal transfer | BM-US-023 |
| BED-050–052 | Enhancement | Return to original/eligible; timestamps; current location | Home bed **Held for return**; patient at procedure unit on history | BM-US-024; BR-G4 |
| BED-053 | Enhancement | Sequential procedure regression | History not overwritten | BM-US-025 |

**Grooming:**

- Home bed operational = **Held for return** (not Vacant, not “present”).
- Return **defaults** to home bed if still valid; other bed → release hold + audit.

---

### 7.7 Centralised bed board (BM-E07)

| BED ID | Class | Requirement summary | Validations / exceptions | Acceptance highlights |
| --- | --- | --- | --- | --- |
| BED-054, 055, 057 | New | Consolidated board; visual statuses | Summary counts reconcile with bed list | BM-US-026 |
| BED-056, 060, 062 | New | PHI-aware details; elapsed occupancy | Ward scope enforced server-side | BM-US-027 |
| BED-058, 059 | New | Filters; navigate to IP record | Same permissions as desk | BM-US-028 |
| BED-061, 063 | New | Pending admissions/transfers; actions | Actions = backend permissions only | BM-US-029 |
| BED-064–066 | New | Refresh; summaries; not-ready reasons | Auto-refresh **60 s** + manual (U-06); realtime later | BM-US-030 |
| BED-067 | New | Backend-first reusable APIs | No duplicate state in UI layer | BM-US-031 |
| **BED-166** | New | Inpatient workspace entry (BM-US-072) | Ward-default view for nurses; admin ward picker (U-06) | BM-US-072 |

**Bed board UX (U-06):** Under Inpatient workspace; responsive grid/list layout; see §16.

---

### 7.8 Discharge and bed release (BM-E08)

| BED ID | Class | Requirement summary | Validations / exceptions | Acceptance highlights |
| --- | --- | --- | --- | --- |
| BED-068–072 | Existing | Discharge flow; close occupancy; Vacant today | Regression on nursing/service validations | BM-US-032 |
| BED-073, 076 | Existing / Enh. | Scheduled discharge visibility; history | Discharge Scheduled does **not** free bed | BM-US-033; BR-03 |
| BED-074, 075 | New | Discharge barriers; post-discharge readiness | Cleaning only after successful discharge; skip via **Healthcare Settings** | BM-US-034 |

**Grooming:** After completed discharge → Cleaning, or Ready/Vacant per global cleaning requirement flag.

---

## 8. Phase 2 — Operational workflows

### 8.1 Housekeeping (BM-E09) — BED-077–087

| Theme | Behaviour | Acceptance |
| --- | --- | --- |
| Task creation | After discharge/release (when cleaning required) | BM-US-035 |
| Assignment | Housekeeping user/team | **Housekeeping User** role (U-07); task and bed scope only |
| Timestamps | cleaning start/end separate from occupancy check-out | BR-G6; BM-US-036 |
| Allocation lock | Bed not allocatable until verified ready | BM-US-037; BED-083 |
| Exceptions | Remarks; re-clean path | BED-084 |
| Reporting | Turnaround vs cleaning duration | BM-US-038 |
| Escalation | Overdue identification | BED-087; advanced rules Future BED-150 |

**Skip cleaning:** Global Healthcare Settings allows skip to Ready/Vacant (with or without housekeeping module enabled).

---

### 8.2 Maintenance and blocking (BM-E10) — BED-088–095

| State | Behaviour |
| --- | --- |
| **Maintenance** | Tracked workflow: reason, start, expected end, completion, return-to-service confirmation |
| **Blocked** | Administrative/clinical hold **without** maintenance task |

Both prevent reservation and allocation. Maintenance completion alone does not make bed allocatable until return-to-service confirmation (BM-US-040–043).

**Note:** L3 BM-US-042 acceptance text is erroneous; use BED-092–093 intent.

---

### 8.3 Suitability rules (BM-E11) — BED-096–102

- Configurable attributes and rules (isolation, gender, care level/ICU).
- **Default:** advisory warning; authorised override with recorded reason.
- **Configurable:** per-rule hard block.
- Re-evaluate at allocation/transfer submit, not only on list load (BM-US-044–046).

**Data sources:** Patient, Inpatient Record, and bed attributes; hospital-configurable rule catalogue per BED-035.

---

### 8.4 Patient transport (BM-E12) — BED-103–112

**Grooming:** Integrated with admit/transfer/procedure movements; not a separate product module.

| Rule | Detail |
| --- | --- |
| Linkage | Transport request links to patient, locations, parent movement |
| Occupancy | Transport status alone **must not** change occupancy |
| Completion | Updates movement only through defined confirmation event |

**Release:** **Phase 2** (BM-E12) per **U-08**. BM-US-047–050 acceptance bullets partially defective — use BED traceability and §8.4.

---

### 8.5 Notifications (BM-E15) — BED-141–149

- Configurable events and recipients (roles/wards).
- Minimum necessary PHI per recipient permissions.
- Log notification delivery; failure does not roll back clinical transaction.
- **BED-150** escalation rules: **Future**.

---

### 8.6 Roles and audit (BM-E16) — BED-151–160, 167–169

| BED / Story | Requirement |
| --- | --- |
| BED-151–153 | Retain core roles; add housekeeping/maintenance access model |
| BED-154–156 | PHI restrictions; actor/timestamp on actions |
| BED-157–160 | Status and lifecycle audit retention |
| BED-159 | Configurable override permissions |
| BED-167–169 / BM-US-071 | Ward assignment; WardScope on lists, board, IP record, reports, APIs |
| BM-US-065–067 | Permission matrix; separation of role vs ward scope |

**Roles (v1.0):** Healthcare Administrator (+ explicit Bed Management admin permission), Physician, Nursing User (ward-scoped), **Housekeeping User** (new — U-07), Maintenance Manager/User (site ERPNext roles may exist), Auditor, Report Manager, Patient portal. Verify permission DocTypes against existing HealthCentral before implementation (U-05).

---

## 9. Phase 3 — Intelligence

### 9.1 Reports and analytics (BM-E13) — BED-113–128

- Retain **Bed Occupancy Rate** and **Inpatient Occupancy** chart (regression first).
- Each report: population, numerator, denominator, period, filters, exclusions, deactivated bed treatment — defined per Level 2 and reconciled in tests.
- Ward scope on report execution.
- Export per permissions (BED-127–128).

### 9.2 Capacity planning (BM-E14) — BED-129–139

- Historical trends, ward summaries, demand comparison, expected admissions/discharges.
- Configurable occupancy thresholds and peak period identification.
- Basic projections with stated assumptions (BED-139).
- **BED-140:** **Future** (advanced predictive).

---

## 10. End-to-end workflows (consolidated)

### 10.1 Planned admission and reservation

1. Create Inpatient Record / schedule admission (no bed hold).
2. Optionally create **Reservation** against bed and window.
3. Reservation visible on board as **Reserved** (protected).
4. On arrival, **Admit** allocates bed → physical occupancy at bed; operational states update per matrix.
5. Convert or release reservation per rules.

### 10.2 Normal transfer

See §7.5 workflow (approval optional; arrival confirmation per L3).

### 10.3 Procedure / OT movement

1. Initiate procedure transfer (distinct API/path).
2. Home ward bed → **Held for return**.
3. Create/extend occupancy at procedure location.
4. On return: default home bed; else new bed + release hold + audit.

### 10.4 Discharge and readiness

1. **Discharge Scheduled:** patient remains in bed.
2. **Discharge completed:** close physical occupancy.
3. If cleaning required (settings): operational **Cleaning** + task; else **Ready/Vacant** per allocatable config.
4. Housekeeping completes → **Ready/Vacant**.

### 10.5 Maintenance / blocked

1. Authorised user starts maintenance or block with reason.
2. Bed non-allocatable for duration.
3. Complete maintenance/block workflow → return-to-service → allocatable state.

---

## 11. Permissions and security

### 11.1 Enforcement layers

1. Frappe role permissions on DocTypes.
2. **Ward scope** via User Permission on Healthcare Service Unit (extend `WardScope` pattern).
3. Patient-level read rules for PHI.
4. Whitelisted methods revalidate availability, scope, and permissions.

### 11.2 Bed board

Same permission outcomes as desk: if transfer is denied on Inpatient Record, it is denied from board (grilling Q21).

### 11.3 Failure mode

Permission denied without leaking PHI in error messages (BM-US-066).

---

## 12. Non-functional requirements

| ID | Requirement |
| --- | --- |
| NFR-001 | Data consistency on allocation and transfer |
| NFR-002 | Prevent conflicting/concurrent allocations |
| NFR-003 | Bed board reflects changes timely (auto-refresh **60 s** + manual per U-06; realtime later) |
| NFR-004 | Usable on desktop and supported tablets |
| NFR-005 | RBAC for patient information |
| NFR-006 | Audit important actions |
| NFR-007 | Scale to many wards/beds |
| NFR-008 | Report performance at expected volumes |
| NFR-009 | Follow Frappe/Healthcare conventions |
| NFR-010 | FHIR-aware design |
| NFR-011 | Future sync: identifiers, validation, errors |
| NFR-012 | Desk usable without Studio |
| NFR-013 | Ward restrictions enforced in backend, not UI-only |

---

## 13. KPI and metric definitions (agreed)

| Metric | Start | End | Notes |
| --- | --- | --- | --- |
| Bed turnaround | Occupancy check-out | Operational Ready/Vacant | Excludes cleaning-only sub-interval unless specified |
| Cleaning duration | Cleaning start | Cleaning complete | **Not** equal to turnaround |
| Bed occupancy rate | Per existing report definition | Regression before change |
| Bed downtime | Maintenance/block start | Return to service | Separate from cleaning |

**Open:** Deactivated beds in denominators (default: excluded per BR-G5).

---

## 14. Proposed data entities (for technical validation)

| Entity | Status | Notes |
| --- | --- | --- |
| Healthcare Service Unit | Existing | Add deactivation, operational readiness, attributes |
| Inpatient Record | Existing | Links to reservation, transfer approval, transport |
| Inpatient Occupancy | Existing | Procedure location; transfer metadata |
| Bed Reservation | Proposed | Overlap + expiry per BR-G2/G3 |
| Bed Status History | Proposed | Or domain audit if sufficient |
| Bed Cleaning Task | Proposed | Evaluate generic Task |
| Bed Maintenance Request | Proposed | Distinct from Blocked state |
| Patient Transport Request | Proposed | Linked to movements |
| Bed Board | Presentation | APIs over authoritative data |

**FHIR:** Align new entity or field groups with ADR 0002; workflows remain Frappe-authoritative.

---

## 15. Integration and FHIR (BED-161–165)

Authoritative behaviour stays in Frappe documents and APIs. FHIR describes how bed management facts **map for export or future sync**. Full rules: **[ADR 0002](../adr/0002-bed-management-fhir-mapping.md)**.

| # | Internal concept | FHIR representation |
| --- | --- | --- |
| 1 | Hospital, ward, room, bed (`Healthcare Service Unit` hierarchy) | **Location** with **`partOf`** |
| 2 | Patient bed allocation and movement (`Inpatient Occupancy` on stay) | **Encounter** with **`Encounter.location`** and **`period`** start/end |
| 3 | Cleaning and maintenance tasks | **Task** linked to bed Location (and Encounter when relevant) |
| 4 | Standard operational readiness (where HL7 operational status applies) | **Location.operationalStatus** |
| 5 | Reserved, Held for return, Ready for allocation (and other non-standard states) | **Internal status codes** (source of truth) plus **FHIR extensions** on Location when serialising |

**Out of scope v1–v2:** Live Medplum synchronisation (**BED-164** Future). **Implementation-time:** extension URLs, profiles, and exact code bindings (technical; does not change the mapping above).

---

## 16. Decisions register (v1.0)

**Functional decisions U-01–U-12 are final** (BA). Technical feasibility and implementation detail are handled during delivery; they do not reopen these outcomes.

### 16.1 Finalized functional decisions (U-01–U-12)

| ID | Status | Decision summary |
| --- | --- | --- |
| **U-01** | **Final** | Dual layer; seven operational states; transition matrix §4.8; Maintenance ≠ Blocked |
| **U-02** | **Final** | Default allocatable Vacant + Ready; setting for Vacant-only; protected states excluded |
| **U-03** | **Final** | Auto expiry after expected admission + configurable grace (**4 h default**); release only if no linked admission/allocation; audited override/extension |
| **U-04** | **Final** | Approval **off** by default; optional selected wards or all inter-ward; approval ≠ arrival; destination **Nursing User** confirms arrival when enabled |
| **U-05** | **Final** | Nursing: assigned wards only (`WardScope` + User Permission); Physician: existing clinical permissions; Admin: explicit hospital-wide Bed Management permission; **no unrestricted access** — align with existing HealthCentral permissions during implementation |
| **U-06** | **Final** | Bed Board under **Inpatient workspace**; nurse ward default; admin ward picker; grid/list; 60s auto-refresh + manual; realtime later |
| **U-07** | **Final** | **Role review:** Healthcare `setup.py` roles = Healthcare Administrator, Physician, Nursing User, Laboratory User, LabTest Approver, Patient — **no Housekeeping role**. Nursing User is inappropriate for cleaning-only staff. Introduce dedicated **Housekeeping User** with task/bed scope only, no unnecessary clinical chart access |
| **U-08** | **Final** | Transport integrated in Bed Management **Phase 2**; linked to movements; transport complete ≠ occupancy change; arrival confirmed by appropriate user |
| **U-09** | **Final** | In-app notifications first; optional email per event; role and ward routing; **no SMS** in initial scope |
| **U-10** | **Final** | **L2 verification:** BED-054–063 define bed board capabilities and BED-067 backend reuse; they do **not** require Inpatient workspace **navigation** or nursing **ward-default landing** (BM-US-072). **BED-166 (New):** *The system shall provide an Inpatient workspace entry point to the Bed Board and a ward-scoped default view for users with ward assignments.* Traceability: **BM-US-072**. Not assigned only to fill numbering gap. |
| **U-11** | **Final** | Workflows **independent of FHIR**; data model **FHIR-compatible**. **Location** (bed/ward hierarchy); **Encounter.location** periods (allocation/movement); **Task** (cleaning/maintenance); **Location.operationalStatus** where standard codes fit; **internal codes + extensions** for Reserved, Held for return, Ready for allocation. **ADR 0002**. No live Medplum sync v1–v2. |
| **U-12** | **Final** | Master traceability register maintained — see [traceability-register.md](./traceability-register.md); FLAG-DEFECT L3 AC; include BED-166–169, BM-US-071/072 |
| **U-13** | **Final** | **GitHub Issues** on `Tacten/HealthCentral`; agent config in `docs/agents/` and root `AGENTS.md`; Bed Management epic [#328](https://github.com/Tacten/HealthCentral/issues/328) |

### 16.2 Reservation behaviour (U-03 detail)

- Reservations supported when bed reservation feature is enabled in Healthcare Settings.
- **Expiry:** expected admission datetime + **grace hours** (default 4).
- **Auto-release:** only when no active admission or valid allocation is linked.
- **Manual extension** and **overlap override:** permission-controlled with reason and audit.

### 16.3 Transfer behaviour (U-04 detail)

- `transfer_approval_mode`: Off | Selected Wards | All Inter-Ward.
- **Approval** accepts or rejects request; does not change occupancy.
- **Arrival confirmation** (when enabled): destination ward **Nursing User** with transfer-complete permission; destination bed revalidated atomically on completion.

### 16.4 Cross-ward access (U-05 detail)

- Extend `WardScope` pattern to bed board, Inpatient Record, lists, search, reports, APIs (BED-167–169, BM-US-071).
- **Bed Management administrator permission:** hospital-wide bed operations visibility/configuration; does not override patient privacy rules.
- Physicians are **not** masked by nursing ward rules; they use existing Patient/Inpatient permissions.
- No emergency break-glass in v1.

### 16.5 Requirement BED-166 (U-10)

| Field | Value |
| --- | --- |
| ID | BED-166 |
| Classification | **New** |
| Phase | 1 |
| Story | BM-US-072 |
| Wording | Inpatient workspace Bed Board entry point and ward-scoped default view for assigned users |
| Rationale | Level 2 requires consolidated bed board (BED-054+) but does not specify workspace discoverability or nursing default ward context |

### 16.6 FHIR mapping detail (U-11)

See §15 and [ADR 0002](../adr/0002-bed-management-fhir-mapping.md). Extension canonical URLs and StructureDefinition bindings are defined during implementation.

---

## 17. Acceptance criteria and test evidence

### 17.1 Global definition of done (from Level 3 §17)

- Existing workflows regression-tested.
- Backend enforces rules without UI.
- Concurrency tests prove no double occupancy.
- Audit fields populated where required.
- Reports reconciled to source data.
- Ward scope bypass attempts fail (URL/API).
- FHIR mapping documented per ADR 0002; live sync marked future where applicable.

### 17.2 Grooming acceptance themes

See numbered themes in [requirements-refinement-addendum.md](./requirements-refinement-addendum.md) (concurrency, reservation, procedure hold, discharge schedule, deactivation, suitability, board permissions).

### 17.3 Story-level criteria

For story-specific bullets, use **BM-US-001–072** in Level 3 **where not defective and not superseded by grooming**. This spec §7–9 is the override for conflicts.

---

## 18. Testing approach (proposed seams)

**Principle:** Test **observable behaviour** through highest feasible seams; prefer existing Healthcare integration test patterns.

### 18.1 Primary seam (recommended)

**Inpatient bed lifecycle API surface:** document methods and whitelisted actions on **Inpatient Record** (admit, transfer, discharge) combined with **Healthcare Service Unit** operational state reads — mirroring `test_inpatient_record` and `test_emergency_record` concurrency patterns.

**Rationale:** One seam covers allocation, transfer, procedure flag, discharge, and bed status outcomes without UI.

### 18.2 Secondary seams

| Seam | Covers |
| --- | --- |
| `WardScope` / User Permission | BED-167–169, BM-US-071, NFR-013 (`test_ward_scope`) |
| Reservation DocType (when added) | Overlap, expiry, BR-G2/G3 |
| Cleaning/maintenance tasks | Operational locks BED-083, 091 |
| Report queries | KPI reconciliation samples |
| Bed board API (new) | Aggregation counts vs bed list; permission masking |

### 18.3 Prior art

- `healthcare/healthcare/doctype/inpatient_record/test_inpatient_record.py`
- `healthcare/healthcare/doctype/healthcare_service_unit/test_healthcare_service_unit.py`
- `healthcare/tests/test_ward_scope.py`
- `healthcare/healthcare/doctype/emergency_record/` (`for_update` occupancy)

These seams are recorded in functional spec v1.0 for test planning. Confirm again before `/to-tickets` if implementation scope changes.

---

## 19. Appendix A — Epic and BED traceability index

| Epic | Phase | Stories | Primary BED range |
| --- | --- | --- | --- |
| BM-E01 | 1 | US-001–003 | 001–008 |
| BM-E02 | 1 | US-004–008 | 009–018 |
| BM-E03 | 1 | US-009–012 | 019–027 |
| BM-E04 | 1 | US-013–017 | 027–036, 096–097, 159 |
| BM-E05 | 1 | US-018–022 | 037–046 |
| BM-E06 | 1 | US-023–025 | 047–053 |
| BM-E07 | 1 | US-026–031, 072 | 054–067 |
| BM-E08 | 1 | US-032–034 | 068–076 |
| BM-E09 | 2 | US-035–039 | 077–087 |
| BM-E10 | 2 | US-040–043 | 088–095 |
| BM-E11 | 2 | US-044–046 | 096–102 |
| BM-E12 | 2 | US-047–050 | 103–112 |
| BM-E13 | 3 | US-051–055 | 113–128 |
| BM-E14 | 3 | US-056–060 | 129–139, 140 Future |
| BM-E15 | 2 | US-061–064 | 141–149, 150 Future |
| BM-E16 | Cross | US-065–067, 071 | 151–160, 167–169 |
| BM-E17 | Design | US-068–070 | 161–165 |

---

## 20. Appendix B — References

- Level 2 PRD (unchanged): `Bed management.docx`
- Level 3 spec (unchanged): `Bed management (1).docx`
- [GLOSSARY.md](./GLOSSARY.md)
- [requirements-refinement-addendum.md](./requirements-refinement-addendum.md)
- [ADR 0001](../adr/0001-bed-management-dual-layer-status.md)
- [ADR 0002](../adr/0002-bed-management-fhir-mapping.md)
- [traceability-register.md](./traceability-register.md)

---

## Document history

| Version | Date | Notes |
| --- | --- | --- |
| 0.1 | 2026-12-11 | Initial consolidated spec from L2, L3, grooming, codebase review |
| **1.0** | 2026-12-11 | BA-final functional baseline: U-01–U-10, U-12 final; transition matrix; BED-166; U-11/U-13 pending with Atul |
| **1.0.1** | 2026-12-11 | Remove cross-team approval framing; record U-01–U-12 (except U-11) as final |
| **1.0.2** | 2026-12-11 | U-11 final: FHIR mapping rules; ADR 0002; workflows independent of FHIR |
| **1.0.3** | 2026-12-11 | U-13 final: GitHub Issues; `docs/agents/` + AGENTS.md |