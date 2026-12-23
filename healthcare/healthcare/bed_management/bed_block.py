# Copyright (c) 2025, Tacten and contributors
# For license information, please see license.txt

from __future__ import annotations

import frappe
from frappe import _

from healthcare.healthcare.bed_management.operational_readiness import (
	BLOCKED,
	MAINTENANCE,
	OPERATIONAL_READINESS_ADMIN_ROLES,
	VACANT,
	VACANT_READY,
	assert_bed_unoccupied_for_operational_hold,
	bed_has_active_assignment,
	transition_operational_readiness,
	validate_operational_readiness_update,
)

BED_BLOCK_CLINICAL_ROLES = frozenset({"Nursing User"})


def user_may_block_or_unblock_bed(service_unit: str) -> bool:
	if set(frappe.get_roles()).intersection(OPERATIONAL_READINESS_ADMIN_ROLES):
		return True
	if not set(frappe.get_roles()).intersection(BED_BLOCK_CLINICAL_ROLES):
		return False

	from healthcare.healthcare.api.nursing_common import WardScope

	scope = WardScope()
	return scope.restricted() and service_unit in scope.units()


def assert_user_may_block_or_unblock_bed(service_unit: str) -> None:
	if user_may_block_or_unblock_bed(service_unit):
		return
	frappe.throw(_("You do not have permission to block or unblock this bed."), frappe.PermissionError)


def _user_may_start_maintenance_on_bed(service_unit: str) -> bool:
	from healthcare.healthcare.bed_management.bed_maintenance import (
		assert_may_access_bed_for_maintenance_start,
		user_may_start_bed_maintenance,
	)

	if not user_may_start_bed_maintenance():
		return False
	try:
		assert_may_access_bed_for_maintenance_start(service_unit)
	except frappe.PermissionError:
		return False
	return True


_TOOLBAR_EMPTY = {"start_maintenance": 0, "block_bed": 0, "unblock_bed": 0}


def _bed_row_is_inpatient_leaf(bed: dict) -> bool:
	return bool(bed.get("inpatient_occupancy")) and not bool(bed.get("is_group"))


def _is_bed_occupied_for_toolbar(
	service_unit: str,
	*,
	occupancy_status: str | None,
	occupied_service_units: frozenset[str],
) -> bool:
	if service_unit in occupied_service_units:
		return True
	return bed_has_active_assignment(service_unit, occupancy_status=occupancy_status)


def _toolbar_for_bed_row(bed: dict, *, occupied: bool) -> dict:
	readiness = bed.get("operational_readiness") or VACANT
	service_unit = bed["name"]
	toolbar = {**_TOOLBAR_EMPTY, "operational_readiness": readiness}
	if readiness in VACANT_READY and not occupied:
		if _user_may_start_maintenance_on_bed(service_unit):
			toolbar["start_maintenance"] = 1
		if user_may_block_or_unblock_bed(service_unit):
			toolbar["block_bed"] = 1
	elif readiness == BLOCKED and user_may_block_or_unblock_bed(service_unit):
		toolbar["unblock_bed"] = 1
	return toolbar


def build_bed_management_toolbars(
	beds: list[dict],
	*,
	occupied_service_units: frozenset[str] | None = None,
) -> dict[str, dict]:
	"""Toolbar flags for many beds using existing HSU row data (bed board refresh)."""
	occupied_service_units = occupied_service_units or frozenset()
	empty = dict(_TOOLBAR_EMPTY)
	result: dict[str, dict] = {}
	for bed in beds:
		name = bed["name"]
		if not _bed_row_is_inpatient_leaf(bed):
			result[name] = empty.copy()
			continue
		occupied = _is_bed_occupied_for_toolbar(
			name,
			occupancy_status=bed.get("occupancy_status"),
			occupied_service_units=occupied_service_units,
		)
		result[name] = _toolbar_for_bed_row(bed, occupied=occupied)
	return result


@frappe.whitelist()
def get_bed_management_toolbar(service_unit: str) -> dict:
	"""Desk toolbar flags for HSU bed actions (permlevel-1 safe for ward nurses)."""
	frappe.has_permission("Healthcare Service Unit", "read", service_unit, throw=True)
	meta = frappe.db.get_value(
		"Healthcare Service Unit",
		service_unit,
		["name", "inpatient_occupancy", "is_group", "operational_readiness", "occupancy_status"],
		as_dict=True,
	)
	if not meta or not _bed_row_is_inpatient_leaf(meta):
		return dict(_TOOLBAR_EMPTY)
	return build_bed_management_toolbars([meta])[service_unit]


def user_may_view_block_reason(service_unit: str) -> bool:
	return user_may_block_or_unblock_bed(service_unit)


def latest_block_reason(service_unit: str) -> str | None:
	state = frappe.db.get_value("Healthcare Service Unit", service_unit, "operational_readiness")
	if state != BLOCKED:
		return None
	return frappe.db.get_value(
		"Bed Operational Status History",
		{"service_unit": service_unit, "to_state": BLOCKED},
		"reason",
		order_by="changed_on desc",
	)


def bed_not_available_user_message(service_unit: str, operational_state: str) -> str:
	if operational_state == BLOCKED:
		if user_may_view_block_reason(service_unit):
			reason = latest_block_reason(service_unit)
			if reason:
				return _("Service Unit {0} is blocked: {1}").format(
					frappe.bold(service_unit), frappe.utils.escape_html(reason)
				)
		return _("Service Unit {0} is blocked and cannot be allocated.").format(frappe.bold(service_unit))

	if operational_state == MAINTENANCE:
		return _("Service Unit {0} is under maintenance and cannot be allocated.").format(
			frappe.bold(service_unit)
		)

	return _("Service Unit {0} is not available for allocation (operational readiness: {1}).").format(
		frappe.bold(service_unit), frappe.bold(operational_state)
	)


def assert_bed_available_for_reservation(service_unit: str) -> None:
	"""Reservation workflow calls this before holding a bed (BM-E03 / #330)."""
	from healthcare.healthcare.bed_management.bed_unit_policy import bed_is_deactivated

	if bed_is_deactivated(service_unit):
		frappe.throw(
			_("Service Unit {0} is deactivated and cannot be reserved.").format(frappe.bold(service_unit)),
			title=_("Bed Not Available"),
		)
	state = frappe.db.get_value("Healthcare Service Unit", service_unit, "operational_readiness") or VACANT
	if state in (BLOCKED, MAINTENANCE):
		frappe.throw(bed_not_available_user_message(service_unit, state), title=_("Bed Not Available"))


def _apply_operational_transition(
	service_unit: str, new_state: str, reason: str, *, check_permission: bool = True
) -> str:
	if check_permission:
		assert_user_may_block_or_unblock_bed(service_unit)

	doc = frappe.get_doc("Healthcare Service Unit", service_unit)
	if not doc.inpatient_occupancy:
		frappe.throw(_("Operational readiness applies only to inpatient beds."))

	from_state = doc.operational_readiness or VACANT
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
	doc.save(ignore_permissions=True)
	return doc.operational_readiness


@frappe.whitelist()
def block_bed(service_unit: str, reason: str) -> str:
	"""Administrative/clinical hold — distinct from maintenance workflow."""
	assert_user_may_block_or_unblock_bed(service_unit)
	reason = (reason or "").strip()
	if not reason:
		frappe.throw(_("A reason is required to block a bed."), title=_("Reason Required"))

	doc = frappe.get_doc("Healthcare Service Unit", service_unit)
	from_state = doc.operational_readiness or VACANT
	if from_state not in VACANT_READY:
		frappe.throw(
			_("Only beds that are Vacant or Ready for allocation can be blocked administratively."),
			title=_("Invalid Block"),
		)

	assert_bed_unoccupied_for_operational_hold(service_unit)

	return _apply_operational_transition(service_unit, BLOCKED, reason, check_permission=False)


@frappe.whitelist()
def unblock_bed(service_unit: str, reason: str, target_state: str = VACANT) -> str:
	assert_user_may_block_or_unblock_bed(service_unit)
	reason = (reason or "").strip()
	if not reason:
		frappe.throw(_("A reason is required to unblock a bed."), title=_("Reason Required"))

	if target_state not in VACANT_READY:
		frappe.throw(
			_(
				"Unblocked beds must return to Vacant or Ready for allocation, not maintenance or other holds."
			),
			title=_("Invalid Unblock"),
		)

	doc = frappe.get_doc("Healthcare Service Unit", service_unit)
	from_state = doc.operational_readiness or VACANT
	if from_state != BLOCKED:
		frappe.throw(_("Only blocked beds can be unblocked through this action."), title=_("Not Blocked"))

	return _apply_operational_transition(service_unit, target_state, reason, check_permission=False)


@frappe.whitelist()
def start_maintenance_hold(service_unit: str, reason: str, expected_end_on: str | None = None) -> str:
	"""Explicit maintenance entry — never uses Blocked as a substitute."""
	from healthcare.healthcare.bed_management.bed_maintenance import start_bed_maintenance

	return start_bed_maintenance(service_unit, reason, expected_end_on=expected_end_on)
