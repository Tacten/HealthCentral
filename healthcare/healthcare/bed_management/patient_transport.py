# Copyright (c) 2025, Tacten and contributors

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import now_datetime

from healthcare.healthcare.api.nursing_common import WardScope
from healthcare.healthcare.bed_management.ward_scope import (
	TRANSPORT_ADMIN_ROLES,
	assert_transport_scope,
	resolve_board_ward,
	user_may_view_service_unit,
)

MOVEMENT_ADMIT = "Admit"
MOVEMENT_TRANSFER = "Transfer"
MOVEMENT_PROCEDURE = "Procedure"

STATUS_REQUESTED = "Requested"
STATUS_IN_TRANSIT = "In Transit"
STATUS_TRANSPORT_COMPLETE = "Transport Complete"
STATUS_ARRIVAL_CONFIRMED = "Arrival Confirmed"
STATUS_CANCELLED = "Cancelled"

OPEN_STATUSES = (STATUS_REQUESTED, STATUS_IN_TRANSIT, STATUS_TRANSPORT_COMPLETE)


def open_transport_statuses() -> tuple[str, ...]:
	if frappe.db.get_single_value("Healthcare Settings", "require_transport_arrival_confirmation"):
		return OPEN_STATUSES
	return (STATUS_REQUESTED, STATUS_IN_TRANSIT)


def assert_origin_destination_differ(origin: str, destination: str) -> None:
	if origin == destination:
		frappe.throw(_("Origin and destination must differ."))


def assert_no_open_transport_for_inpatient(inpatient_record: str, *, except_name: str | None = None) -> None:
	if not inpatient_record:
		frappe.throw(_("Invalid {0}.").format(_("Inpatient Record")))
	# Lock the inpatient row so two creates cannot both pass the open-transport check.
	frappe.db.get_value("Inpatient Record", inpatient_record, "name", for_update=True)
	filters: dict = {
		"inpatient_record": inpatient_record,
		"status": ["in", list(open_transport_statuses())],
	}
	if except_name:
		filters["name"] = ["!=", except_name]
	if frappe.db.exists("Patient Transport Request", filters):
		frappe.throw(
			_("This inpatient already has an open transport request."),
			title=_("Open Transport Request"),
		)


def _whitelist_docname(value, label: str) -> str:
	if not isinstance(value, str) or not value.strip():
		frappe.throw(_("Invalid {0}.").format(label))
	return value.strip()


def is_transport_lifecycle_save() -> bool:
	return bool(getattr(frappe.flags, "in_patient_transport_lifecycle", False))


def save_transport_lifecycle(doc) -> None:
	frappe.flags.in_patient_transport_lifecycle = True
	try:
		doc.save(ignore_permissions=True)
	finally:
		frappe.flags.in_patient_transport_lifecycle = False


def _save_lifecycle_without_occupancy_change(doc, apply) -> None:
	"""Persist lifecycle field changes without altering inpatient occupancy."""
	before = _occupancy_fingerprint(doc.inpatient_record)
	frappe.db.savepoint("patient_transport_lifecycle")
	try:
		apply(doc)
		save_transport_lifecycle(doc)
		after = _occupancy_fingerprint(doc.inpatient_record)
		if before != after:
			frappe.db.rollback(save_point="patient_transport_lifecycle")
			frappe.throw(
				_("This transport action must not change inpatient occupancy."),
				title=_("Occupancy Guard"),
			)
	except Exception:
		frappe.db.rollback(save_point="patient_transport_lifecycle")
		raise
	doc.reload()


def transport_arrival_confirmation_required() -> bool:
	return bool(frappe.db.get_single_value("Healthcare Settings", "require_transport_arrival_confirmation"))


def _occupancy_fingerprint(inpatient_record: str) -> tuple:
	ip = frappe.get_doc("Inpatient Record", inpatient_record)
	open_rows = tuple(
		(
			row.service_unit,
			int(row.left or 0),
			str(row.check_out or ""),
			int(row.transferred_for_procedure or 0),
		)
		for row in ip.inpatient_occupancies
	)
	bed_status = {}
	for row in ip.inpatient_occupancies:
		if not row.left:
			bed_status[row.service_unit] = frappe.db.get_value(
				"Healthcare Service Unit", row.service_unit, "occupancy_status"
			)
	return open_rows, tuple(sorted(bed_status.items()))


def assert_user_may_access_transport(doc, *, for_write: bool = False) -> None:
	frappe.has_permission("Inpatient Record", "read", doc.inpatient_record, throw=True)
	if for_write:
		frappe.has_permission("Inpatient Record", "write", doc.inpatient_record, throw=True)
		if not has_transport_permission(doc, ptype="write"):
			frappe.throw(_("You cannot modify this transport request."), frappe.PermissionError)
	assert_transport_scope(doc.origin_service_unit, doc.destination_service_unit)


def get_permission_query_conditions(user: str | None = None) -> str:
	user = user or frappe.session.user
	if user == "Administrator" or set(frappe.get_roles(user)).intersection(TRANSPORT_ADMIN_ROLES):
		return ""
	scope = WardScope(user)
	if not scope.restricted():
		return ""
	units = _ward_visible_units(scope)
	if not units:
		return "1=0"
	escaped = ", ".join(frappe.db.escape(unit) for unit in units)
	return (
		f"(`tabPatient Transport Request`.origin_service_unit in ({escaped}) "
		f"OR `tabPatient Transport Request`.destination_service_unit in ({escaped}))"
	)


def has_transport_permission(doc, ptype: str = "read", user: str | None = None) -> bool:
	user = user or frappe.session.user
	if isinstance(doc, str):
		doc = frappe.get_doc("Patient Transport Request", doc)
	if not doc.inpatient_record:
		return False
	if not frappe.has_permission("Inpatient Record", "read", doc.inpatient_record, user=user):
		return False
	if ptype in ("write", "create", "delete", "submit", "cancel"):
		if not frappe.has_permission("Inpatient Record", "write", doc.inpatient_record, user=user):
			return False
	if not WardScope(user).restricted():
		return True
	return user_may_view_service_unit(doc.origin_service_unit, user) or user_may_view_service_unit(
		doc.destination_service_unit, user
	)


def _ward_visible_units(scope: WardScope) -> list[str]:
	"""Units in the same wards as the user's assignments, matching document ward checks."""
	from frappe.utils.nestedset import get_descendants_of

	wards = {ward for unit in scope.assigned_units() if (ward := resolve_board_ward(unit))}
	units = set(wards)
	for ward in wards:
		units.update(get_descendants_of("Healthcare Service Unit", ward, ignore_permissions=True))
	return sorted(units)


def active_ward_bed(inpatient_record) -> str | None:
	for occupancy in inpatient_record.inpatient_occupancies:
		if not occupancy.left and not occupancy.transferred_for_procedure:
			return occupancy.service_unit
	return None


def create_transport_request(
	inpatient_record,
	origin_service_unit: str,
	destination_service_unit: str,
	*,
	movement_context: str,
	reference_doctype: str | None = None,
	reference_name: str | None = None,
) -> frappe.Document:
	if movement_context not in (MOVEMENT_ADMIT, MOVEMENT_TRANSFER, MOVEMENT_PROCEDURE):
		frappe.throw(_("Invalid movement context."))

	ip = frappe.get_doc("Inpatient Record", inpatient_record)
	frappe.has_permission("Inpatient Record", "write", ip.name, throw=True)
	assert_transport_scope(origin_service_unit, destination_service_unit)
	assert_origin_destination_differ(origin_service_unit, destination_service_unit)
	assert_no_open_transport_for_inpatient(ip.name)

	doc = frappe.get_doc(
		{
			"doctype": "Patient Transport Request",
			"inpatient_record": ip.name,
			"patient": ip.patient,
			"company": ip.company,
			"movement_context": movement_context,
			"reference_doctype": reference_doctype,
			"reference_name": reference_name,
			"origin_service_unit": origin_service_unit,
			"destination_service_unit": destination_service_unit,
			"status": STATUS_REQUESTED,
			"requested_by": frappe.session.user,
			"requested_on": now_datetime(),
		}
	)
	if not has_transport_permission(doc, ptype="create"):
		frappe.throw(_("You cannot create this transport request."), frappe.PermissionError)
	doc.insert()
	return doc


def start_transport(name: str) -> frappe.Document:
	name = _whitelist_docname(name, _("Patient Transport Request"))
	doc = frappe.get_doc("Patient Transport Request", name)
	assert_user_may_access_transport(doc, for_write=True)
	if doc.status != STATUS_REQUESTED:
		frappe.throw(_("Only requested transports can be started."))

	def apply(transport):
		transport.status = STATUS_IN_TRANSIT

	_save_lifecycle_without_occupancy_change(doc, apply)
	return doc


def complete_transport(name: str) -> frappe.Document:
	name = _whitelist_docname(name, _("Patient Transport Request"))
	doc = frappe.get_doc("Patient Transport Request", name)
	assert_user_may_access_transport(doc, for_write=True)
	if doc.status not in (STATUS_REQUESTED, STATUS_IN_TRANSIT):
		frappe.throw(_("Transport is not in a state that can be completed."))

	def apply(transport):
		transport.status = STATUS_TRANSPORT_COMPLETE
		transport.transport_completed_by = frappe.session.user
		transport.transport_completed_on = now_datetime()

	_save_lifecycle_without_occupancy_change(doc, apply)
	return doc


def confirm_transport_arrival(name: str) -> frappe.Document:
	name = _whitelist_docname(name, _("Patient Transport Request"))
	doc = frappe.get_doc("Patient Transport Request", name)
	assert_user_may_access_transport(doc, for_write=True)
	if doc.status != STATUS_TRANSPORT_COMPLETE:
		frappe.throw(_("Confirm arrival only after transport is marked complete."))
	if not transport_arrival_confirmation_required():
		frappe.throw(
			_("Destination arrival confirmation is not enabled in Healthcare Settings."),
			title=_("Not Configured"),
		)

	def apply(transport):
		transport.status = STATUS_ARRIVAL_CONFIRMED
		transport.arrival_confirmed_by = frappe.session.user
		transport.arrival_confirmed_on = now_datetime()

	_save_lifecycle_without_occupancy_change(doc, apply)
	return doc


def cancel_transport(name: str, reason: str | None = None) -> frappe.Document:
	name = _whitelist_docname(name, _("Patient Transport Request"))
	doc = frappe.get_doc("Patient Transport Request", name)
	assert_user_may_access_transport(doc, for_write=True)
	if doc.status in (STATUS_ARRIVAL_CONFIRMED, STATUS_CANCELLED):
		frappe.throw(_("This transport request cannot be cancelled."))
	if reason is not None and not isinstance(reason, str):
		frappe.throw(_("Invalid {0}.").format(_("Cancellation Reason")))
	clean_reason = (reason or "").strip() or None

	def apply(transport):
		transport.status = STATUS_CANCELLED
		transport.cancellation_reason = clean_reason

	_save_lifecycle_without_occupancy_change(doc, apply)
	return doc


@frappe.whitelist()
def create_patient_transport(
	inpatient_record: str,
	origin_service_unit: str,
	destination_service_unit: str,
	movement_context: str,
	reference_doctype: str | None = None,
	reference_name: str | None = None,
):
	inpatient_record = _whitelist_docname(inpatient_record, _("Inpatient Record"))
	origin_service_unit = _whitelist_docname(origin_service_unit, _("Origin Service Unit"))
	destination_service_unit = _whitelist_docname(destination_service_unit, _("Destination Service Unit"))
	movement_context = _whitelist_docname(movement_context, _("Movement Context"))
	if reference_doctype is not None:
		reference_doctype = _whitelist_docname(reference_doctype, _("Reference DocType"))
	if reference_name is not None:
		reference_name = _whitelist_docname(reference_name, _("Reference Name"))
	doc = create_transport_request(
		inpatient_record,
		origin_service_unit,
		destination_service_unit,
		movement_context=movement_context,
		reference_doctype=reference_doctype,
		reference_name=reference_name,
	)
	return doc.name
