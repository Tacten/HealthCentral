# Copyright (c) 2025, Tacten and contributors
# For license information, please see license.txt

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import now_datetime

from healthcare.healthcare.bed_management.operational_readiness import (
	CLEANING,
	MAINTENANCE,
	bed_change_actor,
	bed_has_active_assignment,
	is_inpatient_bed,
)

BED_METADATA_ADMIN_ROLES = frozenset({"Healthcare Administrator", "System Manager"})

BED_ATTRIBUTE_FIELDS = (
	"bed_category",
	"isolation_level",
	"gender_suitability",
	"oxygen_available",
	"ventilator_available",
)

RESERVATION_ACTIVE = "Active"


def user_may_manage_bed_unit_metadata() -> bool:
	return bool(set(frappe.get_roles()).intersection(BED_METADATA_ADMIN_ROLES))


def may_manage_bed_unit_metadata(service_unit: str) -> bool:
	if user_may_manage_bed_unit_metadata():
		return True

	from healthcare.healthcare.api.nursing_common import WardScope

	scope = WardScope()
	return bool(scope.restricted() and service_unit in scope.units())


def assert_may_manage_bed_unit_metadata(service_unit: str) -> None:
	if may_manage_bed_unit_metadata(service_unit):
		return

	frappe.throw(_("You do not have permission to manage this bed."), frappe.PermissionError)


def bed_is_deactivated(service_unit: str) -> bool:
	if not is_inpatient_bed(service_unit):
		return False
	return bool(frappe.db.get_value("Healthcare Service Unit", service_unit, "bed_unit_deactivated"))


def bed_has_live_reservation(service_unit: str) -> bool:
	if not frappe.db.table_exists("Bed Reservation"):
		return False
	return bool(
		frappe.db.exists(
			"Bed Reservation",
			{"service_unit": service_unit, "status": RESERVATION_ACTIVE, "docstatus": 1},
		)
	)


def bed_has_open_housekeeping_task(service_unit: str) -> bool:
	if not frappe.db.table_exists("Bed Housekeeping Task"):
		return False
	from healthcare.healthcare.bed_management.housekeeping_task import HOUSEKEEPING_ACTIVE_STATUSES

	return bool(
		frappe.db.exists(
			"Bed Housekeeping Task",
			{"service_unit": service_unit, "status": ["in", list(HOUSEKEEPING_ACTIVE_STATUSES)]},
		)
	)


def bed_has_blocking_cleaning_or_maintenance(
	service_unit: str, *, operational_readiness: str | None = None
) -> bool:
	if operational_readiness is None:
		operational_readiness = frappe.db.get_value(
			"Healthcare Service Unit", service_unit, "operational_readiness"
		)
	if operational_readiness in (CLEANING, MAINTENANCE):
		return True
	if bed_has_open_housekeeping_task(service_unit):
		return True
	from healthcare.healthcare.bed_management.bed_maintenance import bed_has_active_maintenance_task

	return bed_has_active_maintenance_task(service_unit)


def deactivation_blockers(service_unit: str, *, operational_readiness: str | None = None) -> list[str]:
	blockers: list[str] = []
	if bed_has_active_assignment(service_unit):
		blockers.append(_("An inpatient is physically present or assigned to this bed."))
	if bed_has_live_reservation(service_unit):
		blockers.append(_("A live bed reservation is active for this bed."))
	if bed_has_blocking_cleaning_or_maintenance(service_unit, operational_readiness=operational_readiness):
		blockers.append(_("Cleaning or maintenance is in progress for this bed."))
	return blockers


def assert_bed_not_deactivated_for_assignment(service_unit: str) -> None:
	if not bed_is_deactivated(service_unit):
		return
	frappe.throw(
		_("Service Unit {0} is deactivated and cannot be assigned.").format(frappe.bold(service_unit)),
		title=_("Bed Deactivated"),
	)


def validate_bed_unit_deactivation(
	service_unit: str, *, activating: bool = False, operational_readiness: str | None = None
) -> None:
	if activating:
		return

	blockers = deactivation_blockers(service_unit, operational_readiness=operational_readiness)
	if not blockers:
		return

	frappe.throw(
		_("This bed cannot be deactivated:<br>{0}").format("<br>".join(f"• {reason}" for reason in blockers)),
		title=_("Deactivation Blocked"),
	)


def record_bed_attribute_history(
	service_unit: str, fieldname: str, old_value: str | None, new_value: str | None
) -> None:
	if (old_value or "") == (new_value or ""):
		return

	frappe.get_doc(
		{
			"doctype": "Bed Attribute History",
			"service_unit": service_unit,
			"attribute": fieldname,
			"previous_value": old_value or "",
			"new_value": new_value or "",
			"changed_by": bed_change_actor(),
			"changed_on": now_datetime(),
		}
	).insert(ignore_permissions=True)


def validate_bed_attribute_changes(
	service_unit: str, previous: frappe.model.document.Document | None, doc: frappe.model.document.Document
) -> None:
	if doc.is_new() or not previous:
		return

	for fieldname in BED_ATTRIBUTE_FIELDS:
		old_value = getattr(previous, fieldname, None)
		new_value = getattr(doc, fieldname, None)
		if (old_value or "") == (new_value or ""):
			continue
		assert_may_manage_bed_unit_metadata(service_unit)
		pending = getattr(doc.flags, "pending_bed_attribute_history", None)
		if pending is None:
			pending = []
			doc.flags.pending_bed_attribute_history = pending
		pending.append((fieldname, old_value, new_value))


def write_pending_bed_attribute_history(doc: frappe.model.document.Document) -> None:
	pending = getattr(doc.flags, "pending_bed_attribute_history", None)
	if not pending:
		return
	for fieldname, old_value, new_value in pending:
		record_bed_attribute_history(doc.name, fieldname, old_value, new_value)
	doc.flags.pending_bed_attribute_history = None


def validate_bed_deactivation_change(
	service_unit: str, previous: frappe.model.document.Document | None, doc: frappe.model.document.Document
) -> None:
	if not cint_inpatient(doc):
		return

	was_deactivated = bool(previous and previous.bed_unit_deactivated) if previous else False
	now_deactivated = bool(doc.bed_unit_deactivated)
	if was_deactivated == now_deactivated:
		return

	assert_may_manage_bed_unit_metadata(service_unit)
	if now_deactivated:
		validate_bed_unit_deactivation(
			service_unit, operational_readiness=getattr(doc, "operational_readiness", None) or None
		)


def cint_inpatient(doc) -> bool:
	return bool(doc.inpatient_occupancy) and not bool(doc.is_group)


@frappe.whitelist()
def update_inpatient_bed_attributes(
	service_unit: str,
	bed_category: str | None = None,
	isolation_level: str | None = None,
	gender_suitability: str | None = None,
	oxygen_available: int | str | None = None,
	ventilator_available: int | str | None = None,
) -> str:
	"""Ward-facing API to update permlevel-1 bed metadata from the bed board."""
	doc = frappe.get_doc("Healthcare Service Unit", service_unit)
	if not cint_inpatient(doc):
		frappe.throw(_("Operational metadata applies only to inpatient beds."), title=_("Invalid Bed"))

	assert_may_manage_bed_unit_metadata(service_unit)

	updates: dict[str, str | None] = {}
	if bed_category is not None:
		updates["bed_category"] = bed_category
	if isolation_level is not None:
		updates["isolation_level"] = isolation_level
	if gender_suitability is not None:
		updates["gender_suitability"] = gender_suitability
	if oxygen_available is not None:
		updates["oxygen_available"] = int(oxygen_available or 0)
	if ventilator_available is not None:
		updates["ventilator_available"] = int(ventilator_available or 0)
	if not updates:
		frappe.throw(_("No attributes were provided to update."), title=_("Nothing to save"))

	for fieldname, value in updates.items():
		setattr(doc, fieldname, value or "")

	# Ward nurses may update permlevel-1 metadata without HSU write role.
	doc.save(ignore_permissions=True)
	return doc.name
