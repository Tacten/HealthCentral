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

OPERATIONAL_READINESS_ADMIN_ROLES = (
	"Healthcare Administrator",
	"System Manager",
	"Bed Management Administrator",
)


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

	from healthcare.healthcare.bed_management.bed_permissions import is_bed_override_active

	if is_bed_override_active():
		return

	if (from_state, to_state) not in ALLOWED_TRANSITIONS:
		frappe.throw(
			_("Cannot change operational readiness from {0} to {1}.").format(
				frappe.bold(from_state), frappe.bold(to_state)
			),
			title=_("Invalid Transition"),
		)


def transition_requires_reason(from_state: str, to_state: str) -> bool:
	return BLOCKED in (from_state, to_state)


def validate_transition_reason(from_state: str, to_state: str, reason: str | None) -> None:
	if from_state == to_state:
		return
	if transition_requires_reason(from_state, to_state) and not (reason or "").strip():
		frappe.throw(
			_("A reason is required when blocking or unblocking a bed."),
			title=_("Reason Required"),
		)


def validate_state_for_physical_occupancy(service_unit: str, state: str) -> None:
	if state not in VACANT_READY:
		return
	if has_active_physical_occupancy(service_unit):
		frappe.throw(
			_(
				"Cannot set operational readiness to {0} while a patient is physically present in this bed."
			).format(frappe.bold(state)),
			title=_("Patient Physically Present"),
		)


def user_may_edit_operational_readiness() -> bool:
	if getattr(frappe.flags, "via_operational_readiness_transition", False):
		return True
	roles = set(frappe.get_roles())
	return bool(roles.intersection(OPERATIONAL_READINESS_ADMIN_ROLES))


def assert_user_may_edit_operational_readiness() -> None:
	if user_may_edit_operational_readiness():
		return
	frappe.throw(
		_("Only Healthcare Administrators may change operational readiness on this form."),
		frappe.PermissionError,
	)


def is_inpatient_bed(service_unit: str) -> bool:
	return bool(frappe.db.get_value("Healthcare Service Unit", service_unit, "inpatient_occupancy"))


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
	if not is_inpatient_bed(service_unit):
		return False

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


def validate_operational_readiness_update(
	service_unit: str,
	from_state: str,
	to_state: str,
	reason: str | None = None,
	*,
	check_permission: bool = True,
) -> None:
	if from_state == to_state:
		return

	if check_permission:
		assert_user_may_edit_operational_readiness()

	validate_transition(from_state, to_state)
	validate_transition_reason(from_state, to_state, reason)
	validate_state_for_physical_occupancy(service_unit, to_state)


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


def _apply_operational_readiness_transition(
	service_unit: str, new_state: str, reason: str | None = None
) -> str:
	doc = frappe.get_doc("Healthcare Service Unit", service_unit)
	if not doc.inpatient_occupancy:
		frappe.throw(_("Operational readiness applies only to inpatient beds."))

	from_state = doc.operational_readiness or VACANT
	reason = (reason or "").strip() or None
	validate_operational_readiness_update(
		service_unit,
		from_state,
		new_state,
		reason,
		check_permission=False,
	)

	doc.operational_readiness = new_state
	doc.flags.via_operational_readiness_transition = True
	doc.flags.transition_reason = reason
	doc.save()

	return doc.operational_readiness


@frappe.whitelist()
def transition_operational_readiness(service_unit: str, new_state: str, reason: str | None = None) -> str:
	frappe.only_for(OPERATIONAL_READINESS_ADMIN_ROLES)
	return _apply_operational_readiness_transition(service_unit, new_state, reason)


@frappe.whitelist()
def transition_operational_readiness_with_override(
	service_unit: str,
	new_state: str,
	override_reason: str,
	reason: str | None = None,
) -> str:
	from healthcare.healthcare.bed_management.bed_override import insert_bed_override_log
	from healthcare.healthcare.bed_management.bed_permissions import (
		OVERRIDE_OPERATIONAL_READINESS,
		assert_may_override,
	)

	doc = frappe.get_doc("Healthcare Service Unit", service_unit)
	from_state = doc.operational_readiness or VACANT
	assert_may_override(OVERRIDE_OPERATIONAL_READINESS, override_reason)
	frappe.flags.bed_management_override = True
	try:
		result = _apply_operational_readiness_transition(service_unit, new_state, reason)
		insert_bed_override_log(
			OVERRIDE_OPERATIONAL_READINESS,
			override_reason,
			service_unit=service_unit,
			reference_doctype="Healthcare Service Unit",
			reference_name=service_unit,
			detail=_("Operational readiness {0} → {1}").format(from_state, new_state),
		)
		return result
	finally:
		frappe.flags.bed_management_override = False
