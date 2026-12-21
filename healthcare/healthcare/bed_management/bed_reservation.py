# Copyright (c) 2025, Tacten and contributors
# For license information, please see license.txt

from __future__ import annotations

from datetime import datetime, timedelta

import frappe
from frappe import _
from frappe.utils import get_datetime, now_datetime

from healthcare.healthcare.bed_management.operational_readiness import (
	READY,
	RESERVED,
	VACANT,
	has_active_physical_occupancy,
	is_inpatient_bed,
	record_status_history,
	validate_transition,
)

RESERVATION_ACTIVE = "Active"
RESERVATION_RELEASED = "Released"
RESERVATION_EXPIRED = "Expired"
RESERVATION_CANCELLED = "Cancelled"

from healthcare.healthcare.bed_management.bed_permissions import OVERRIDE_RESERVATION, user_may_override

RESERVATION_OVERRIDE_ROLES = frozenset({"Healthcare Administrator", "System Manager"})


def patient_has_active_reservation_for_bed(patient: str, service_unit: str) -> bool:
	return bool(
		frappe.db.exists(
			"Bed Reservation",
			{
				"patient": patient,
				"service_unit": service_unit,
				"status": RESERVATION_ACTIVE,
				"docstatus": 1,
			},
		)
	)


def assert_bed_reservations_enabled() -> None:
	if not frappe.db.get_single_value("Healthcare Settings", "bed_reservation_enabled"):
		frappe.throw(
			_("Bed reservations are disabled in Healthcare Settings."),
			title=_("Reservation Disabled"),
		)


def get_reservation_grace_hours() -> float:
	grace_hours = frappe.db.get_single_value("Healthcare Settings", "bed_reservation_grace_hours")
	return float(4 if grace_hours is None else grace_hours)


def compute_expires_on(expected_admission: datetime | str) -> datetime:
	admission = get_datetime(expected_admission)
	return admission + timedelta(hours=get_reservation_grace_hours())


def user_may_override_reservation_overlap() -> bool:
	return user_may_override(OVERRIDE_RESERVATION)


def assert_user_may_access_bed_reservation(reservation_name: str) -> None:
	"""Enforce DocType permissions and ward scope for reservation maintenance APIs."""
	reservation = frappe.get_doc("Bed Reservation", reservation_name)
	reservation.check_permission("write")

	from healthcare.healthcare.api.nursing_common import WardScope

	roles = set(frappe.get_roles())
	if roles.intersection(RESERVATION_OVERRIDE_ROLES):
		return

	scope = WardScope()
	if not scope.restricted():
		return

	if reservation.service_unit not in scope.units():
		frappe.throw(
			_("You do not have access to reservations for bed {0}.").format(
				frappe.bold(reservation.service_unit)
			),
			frappe.PermissionError,
		)


def intervals_overlap(start_a: datetime, end_a: datetime, start_b: datetime, end_b: datetime) -> bool:
	return start_a < end_b and start_b < end_a


def find_overlapping_reservations(
	service_unit: str,
	reserved_from: datetime,
	expires_on: datetime,
	*,
	exclude_name: str | None = None,
) -> list[str]:
	br = frappe.qb.DocType("Bed Reservation")
	query = (
		frappe.qb.from_(br)
		.select(br.name)
		.where(br.service_unit == service_unit)
		.where(br.docstatus == 1)
		.where(br.status == RESERVATION_ACTIVE)
		.where(br.reserved_from < expires_on)
		.where(br.expires_on > reserved_from)
	)
	if exclude_name:
		query = query.where(br.name != exclude_name)
	return query.run(pluck="name")


def validate_no_overlap_or_override(
	service_unit: str,
	reserved_from: datetime,
	expires_on: datetime,
	*,
	exclude_name: str | None = None,
	overlap_override: bool = False,
	overlap_override_reason: str | None = None,
) -> None:
	overlapping = find_overlapping_reservations(
		service_unit, reserved_from, expires_on, exclude_name=exclude_name
	)
	if not overlapping:
		return

	if overlap_override and user_may_override_reservation_overlap():
		if not (overlap_override_reason or "").strip():
			frappe.throw(
				_("A reason is required when overriding a reservation overlap."),
				title=_("Reason Required"),
			)
		record_overlap_override_audit(service_unit, overlapping, overlap_override_reason)
		return

	frappe.throw(
		_("Bed {0} already has an active reservation ({1}) that overlaps this window.").format(
			frappe.bold(service_unit), frappe.bold(", ".join(overlapping))
		),
		title=_("Reservation Overlap"),
	)


def record_overlap_override_audit(
	service_unit: str, overlapping_names: list[str], reason: str | None
) -> None:
	frappe.get_doc(
		{
			"doctype": "Bed Reservation Audit",
			"service_unit": service_unit,
			"action": "Overlap Override",
			"detail": _("Allowed overlap with reservations: {0}").format(", ".join(overlapping_names)),
			"reason": reason,
			"performed_by": _audit_performed_by(),
		}
	).insert(ignore_permissions=True)


def _audit_performed_by() -> str:
	user = frappe.session.user
	if user and frappe.db.exists("User", user):
		return user
	return "Administrator"


def record_reservation_audit(
	reservation_name: str,
	service_unit: str,
	action: str,
	reason: str | None = None,
	detail: str | None = None,
) -> None:
	frappe.get_doc(
		{
			"doctype": "Bed Reservation Audit",
			"bed_reservation": reservation_name,
			"service_unit": service_unit,
			"action": action,
			"reason": reason,
			"detail": detail,
			"performed_by": _audit_performed_by(),
		}
	).insert(ignore_permissions=True)


def reservation_has_active_allocation(reservation) -> bool:
	if reservation.inpatient_record:
		status = frappe.db.get_value("Inpatient Record", reservation.inpatient_record, "status")
		if status in ("Admitted", "Discharge Scheduled"):
			for row in frappe.get_all(
				"Inpatient Occupancy",
				filters={
					"parent": reservation.inpatient_record,
					"service_unit": reservation.service_unit,
					"left": 0,
				},
				pluck="name",
			):
				if row:
					return True
	if reservation.patient and has_active_physical_occupancy(reservation.service_unit):
		occupancy_patient = frappe.db.get_value(
			"Inpatient Occupancy",
			{"service_unit": reservation.service_unit, "left": 0},
			"parent",
		)
		if occupancy_patient:
			patient = frappe.db.get_value("Inpatient Record", occupancy_patient, "patient")
			return patient == reservation.patient
	return False


def release_target_state() -> str:
	if frappe.db.get_single_value("Healthcare Settings", "bed_restrict_allocatable_to_vacant"):
		return VACANT
	return READY


def apply_bed_reserved(
	service_unit: str,
	*,
	reservation_reason: str | None = None,
	reserved_until: datetime | str | None = None,
	reserved_for_patient: str | None = None,
) -> None:
	doc = frappe.get_doc("Healthcare Service Unit", service_unit)
	if not doc.inpatient_occupancy:
		frappe.throw(_("Reservations apply only to inpatient beds."))

	from_state = doc.operational_readiness or VACANT
	validate_transition(from_state, RESERVED)
	doc.operational_readiness = RESERVED
	if reserved_until:
		doc.bed_reserved_until = get_datetime(reserved_until)
	if reserved_for_patient:
		doc.bed_reserved_for_patient = reserved_for_patient
	doc.flags.via_operational_readiness_transition = True
	doc.flags.transition_reason = reservation_reason
	doc.save(ignore_permissions=True)


def release_bed_from_reservation(service_unit: str, *, reason: str | None = None) -> None:
	if frappe.db.exists(
		"Bed Reservation",
		{"service_unit": service_unit, "status": RESERVATION_ACTIVE, "docstatus": 1},
	):
		return

	if has_active_physical_occupancy(service_unit):
		return

	doc = frappe.get_doc("Healthcare Service Unit", service_unit)
	if doc.operational_readiness != RESERVED:
		return

	target = release_target_state()
	from_state = doc.operational_readiness
	validate_transition(from_state, target)
	doc.operational_readiness = target
	doc.flags.via_operational_readiness_transition = True
	doc.flags.transition_reason = reason
	doc.save(ignore_permissions=True)
	record_status_history(service_unit, from_state, target, reason=reason)


def clear_reserved_operational_state_after_admission(service_unit: str, reason: str | None) -> None:
	"""After admit, occupancy is authoritative; drop Reserved without implying the bed is free."""
	from_state = frappe.db.get_value("Healthcare Service Unit", service_unit, "operational_readiness")
	if from_state != RESERVED:
		return

	frappe.db.set_value(
		"Healthcare Service Unit",
		service_unit,
		"operational_readiness",
		VACANT,
		update_modified=True,
	)
	record_status_history(service_unit, from_state, VACANT, reason=reason)


def release_reservation_doc(reservation, *, status: str, reason: str | None, action: str) -> None:
	frappe.db.set_value(
		"Bed Reservation",
		reservation.name,
		"status",
		status,
		update_modified=True,
	)
	reservation.status = status
	record_reservation_audit(reservation.name, reservation.service_unit, action, reason=reason)
	if has_active_physical_occupancy(reservation.service_unit) and reservation_has_active_allocation(
		reservation
	):
		clear_reserved_operational_state_after_admission(reservation.service_unit, reason=reason)
	else:
		release_bed_from_reservation(reservation.service_unit, reason=reason)


def expire_due_bed_reservations() -> None:
	"""Mark Active reservations past expires_on as Expired and release the bed when safe.

	Scheduled on the `all` tick (~5 minutes) and when the inpatient bed board loads.
	"""
	due = frappe.get_all(
		"Bed Reservation",
		filters={
			"status": RESERVATION_ACTIVE,
			"docstatus": 1,
			"expires_on": ["<=", now_datetime()],
		},
		fields=["name"],
	)
	for row in due:
		locked = frappe.db.get_value(
			"Bed Reservation",
			row.name,
			["status", "expires_on"],
			as_dict=True,
			for_update=True,
		)
		if not locked or locked.status != RESERVATION_ACTIVE:
			continue
		if get_datetime(locked.expires_on) > now_datetime():
			continue
		reservation = frappe.get_doc("Bed Reservation", row.name)
		if reservation_has_active_allocation(reservation):
			continue
		release_reservation_doc(
			reservation,
			status=RESERVATION_EXPIRED,
			reason=_("Auto-released after grace period."),
			action="Expire",
		)
		from healthcare.healthcare.bed_management.bed_event_notifications import (
			EVENT_RESERVATION_EXPIRED,
			deliver_bed_event,
		)

		deliver_bed_event(
			EVENT_RESERVATION_EXPIRED,
			{"service_unit": reservation.service_unit, "patient": reservation.patient},
		)


def complete_reservations_for_admission(patient: str, service_unit: str) -> None:
	active = frappe.get_all(
		"Bed Reservation",
		filters={
			"service_unit": service_unit,
			"status": RESERVATION_ACTIVE,
			"docstatus": 1,
			"patient": patient,
		},
		pluck="name",
	)
	for name in active:
		reservation = frappe.get_doc("Bed Reservation", name)
		release_reservation_doc(
			reservation,
			status=RESERVATION_RELEASED,
			reason=_("Completed on patient admission."),
			action="Complete on Admit",
		)
