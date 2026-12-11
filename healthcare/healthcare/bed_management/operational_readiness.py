# Copyright (c) 2025, Tacten and contributors
# For license information, please see license.txt

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import now_datetime

VACANT = "Vacant"
READY = "Ready for allocation"
RESERVED = "Reserved"
CLEANING = "Cleaning"
MAINTENANCE = "Maintenance"
BLOCKED = "Blocked"
HELD_FOR_RETURN = "Held for return"

OPERATIONAL_STATES = (
	VACANT,
	READY,
	RESERVED,
	CLEANING,
	MAINTENANCE,
	BLOCKED,
	HELD_FOR_RETURN,
)

PROTECTED_STATES = frozenset({RESERVED, HELD_FOR_RETURN})

VACANT_READY = (VACANT, READY)


def _build_allowed_transitions() -> set[tuple[str, str]]:
	allowed: set[tuple[str, str]] = set()

	for source in VACANT_READY:
		for target in (RESERVED, CLEANING, MAINTENANCE, BLOCKED, HELD_FOR_RETURN):
			allowed.add((source, target))

	allowed.add((VACANT, READY))
	allowed.add((READY, VACANT))

	for target in VACANT_READY:
		allowed.add((RESERVED, target))
		allowed.add((CLEANING, target))
		allowed.add((MAINTENANCE, target))
		allowed.add((BLOCKED, target))
		allowed.add((HELD_FOR_RETURN, target))

	return allowed


ALLOWED_TRANSITIONS = _build_allowed_transitions()


def validate_operational_state(state: str) -> None:
	if state not in OPERATIONAL_STATES:
		frappe.throw(
			_("{0} is not a valid operational readiness state.").format(frappe.bold(state)),
			title=_("Invalid Bed State"),
		)


def validate_transition(from_state: str, to_state: str) -> None:
	validate_operational_state(from_state)
	validate_operational_state(to_state)

	if from_state == to_state:
		return

	if (from_state, to_state) not in ALLOWED_TRANSITIONS:
		frappe.throw(
			_("Cannot change operational readiness from {0} to {1}.").format(
				frappe.bold(from_state), frappe.bold(to_state)
			),
			title=_("Invalid Transition"),
		)


def get_allocatable_operational_states() -> frozenset[str]:
	if frappe.db.get_single_value("Healthcare Settings", "bed_restrict_allocatable_to_vacant"):
		return frozenset({VACANT})
	return frozenset({VACANT, READY})


def has_active_physical_occupancy(service_unit: str) -> bool:
	"""Physical presence is authoritative on Inpatient Occupancy rows, not operational readiness."""
	return bool(
		frappe.db.exists(
			"Inpatient Occupancy",
			{"service_unit": service_unit, "left": 0},
		)
	)


def is_operational_state_allocatable(state: str) -> bool:
	return state in get_allocatable_operational_states()


def is_bed_in_open_allocatable_pool(service_unit: str, *, operational_state: str | None = None) -> bool:
	if operational_state is None:
		operational_state = frappe.db.get_value(
			"Healthcare Service Unit", service_unit, "operational_readiness"
		)

	if not operational_state:
		operational_state = VACANT

	if operational_state in PROTECTED_STATES:
		return False

	if not is_operational_state_allocatable(operational_state):
		return False

	if has_active_physical_occupancy(service_unit):
		return False

	return True


def record_status_history(
	service_unit: str,
	from_state: str,
	to_state: str,
	reason: str | None = None,
) -> None:
	frappe.get_doc(
		{
			"doctype": "Bed Operational Status History",
			"service_unit": service_unit,
			"from_state": from_state,
			"to_state": to_state,
			"reason": reason,
			"changed_by": frappe.session.user,
			"changed_on": now_datetime(),
		}
	).insert(ignore_permissions=True)


@frappe.whitelist()
def transition_operational_readiness(service_unit: str, new_state: str, reason: str | None = None) -> str:
	frappe.only_for(("Healthcare Administrator", "System Manager"))
	doc = frappe.get_doc("Healthcare Service Unit", service_unit)
	if not doc.inpatient_occupancy:
		frappe.throw(_("Operational readiness applies only to inpatient beds."))

	from_state = doc.operational_readiness or VACANT
	validate_transition(from_state, new_state)

	doc.operational_readiness = new_state
	doc.flags.transition_reason = reason
	doc.save()

	return doc.operational_readiness
