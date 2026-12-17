# Copyright (c) 2025, Tacten and contributors

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import get_datetime, now_datetime

from healthcare.healthcare.api.bed_board import resolve_board_ward
from healthcare.healthcare.api.nursing_common import WardScope

TRANSFER_APPROVAL_MODE_OFF = "Off"
TRANSFER_APPROVAL_MODE_SELECTED = "Selected Wards"
TRANSFER_APPROVAL_MODE_ALL_INTER_WARD = "All Inter-Ward"

STATUS_PENDING_APPROVAL = "Pending Approval"
STATUS_PENDING_ARRIVAL = "Pending Arrival"
STATUS_COMPLETED = "Completed"
STATUS_REJECTED = "Rejected"
STATUS_CANCELLED = "Cancelled"

TRANSFER_ADMIN_ROLES = frozenset({"Healthcare Administrator", "System Manager"})


def _settings() -> frappe._dict:
	return frappe.get_cached_doc("Healthcare Settings")


def transfer_reason_required() -> bool:
	return bool(_settings().get("require_transfer_reason"))


def arrival_confirmation_required() -> bool:
	return bool(_settings().get("require_transfer_arrival_confirmation"))


def is_inter_ward_transfer(from_bed: str, to_bed: str) -> bool:
	from_ward = resolve_board_ward(from_bed)
	to_ward = resolve_board_ward(to_bed)
	return bool(from_ward and to_ward and from_ward != to_ward)


def transfer_approval_required(from_bed: str, to_bed: str) -> bool:
	mode = _settings().get("transfer_approval_mode") or TRANSFER_APPROVAL_MODE_OFF
	if mode == TRANSFER_APPROVAL_MODE_OFF:
		return False
	if not is_inter_ward_transfer(from_bed, to_bed):
		return False
	if mode == TRANSFER_APPROVAL_MODE_ALL_INTER_WARD:
		return True
	if mode == TRANSFER_APPROVAL_MODE_SELECTED:
		dest_ward = resolve_board_ward(to_bed)
		selected = {row.ward for row in _settings().get("transfer_approval_wards", [])}
		return dest_ward in selected
	return False


def workflow_transfer_required(from_bed: str, to_bed: str) -> bool:
	return transfer_approval_required(from_bed, to_bed) or arrival_confirmation_required()


def active_ward_bed(inpatient_record) -> str | None:
	for occupancy in inpatient_record.inpatient_occupancies:
		if not occupancy.left and not occupancy.transferred_for_procedure:
			return occupancy.service_unit
	return None


def active_procedure_bed(inpatient_record) -> str | None:
	for occupancy in inpatient_record.inpatient_occupancies:
		if not occupancy.left and occupancy.transferred_for_procedure:
			return occupancy.service_unit
	return None


def patient_on_service_unit(inpatient_record, service_unit: str) -> bool:
	if active_ward_bed(inpatient_record) == service_unit:
		return True
	if active_procedure_bed(inpatient_record) == service_unit:
		return True
	return False


def departing_active_procedure_bed(inpatient_record, leave_from: str | None) -> bool:
	"""True when closing `leave_from` ends an active procedure occupancy row."""
	if not leave_from:
		return False
	return active_procedure_bed(inpatient_record) == leave_from


def is_duplicate_transfer_event(
	inpatient_record, from_service_unit: str, to_service_unit: str, check_in
) -> bool:
	"""True only when the latest history row matches this same transfer event (retry/idempotency)."""
	last_name = frappe.db.get_value(
		"Inpatient Transfer History",
		{"inpatient_record": inpatient_record.name},
		"name",
		order_by="completed_on desc, creation desc",
	)
	if not last_name:
		return False
	last_row = frappe.get_doc("Inpatient Transfer History", last_name)
	if last_row.from_service_unit != from_service_unit or last_row.to_service_unit != to_service_unit:
		return False
	return get_datetime(last_row.check_in) == get_datetime(check_in)


def assert_transfer_reason(transfer_reason: str | None) -> None:
	if transfer_reason_required() and not (transfer_reason or "").strip():
		frappe.throw(_("Transfer reason is required."), title=_("Reason Required"))


def _user_may_act_on_transfer_bed(bed: str) -> bool:
	if set(frappe.get_roles()).intersection(TRANSFER_ADMIN_ROLES):
		return True
	if "Nursing User" not in frappe.get_roles():
		return False
	ward = resolve_board_ward(bed)
	scope = WardScope()
	if not scope.restricted():
		return True
	return scope.may_view_ward(ward)


def user_may_act_on_destination(destination_bed: str, patient: str) -> bool:
	del patient  # destination ward access does not require the patient to occupy it yet
	return _user_may_act_on_transfer_bed(destination_bed)


def user_may_act_on_source(source_bed: str, patient: str) -> bool:
	del patient
	return _user_may_act_on_transfer_bed(source_bed)


def process_patient_transfer(
	inpatient_record,
	service_unit: str,
	check_in,
	leave_from: str | None,
	*,
	transfer_reason: str | None = None,
	suitability_override_reason: str | None = None,
):
	from healthcare.healthcare.doctype.inpatient_record.inpatient_record import (
		patient_leave_service_unit,
		transfer_patient,
	)

	assert_transfer_reason(transfer_reason)
	if not leave_from:
		leave_from = active_ward_bed(inpatient_record)
	if not leave_from:
		frappe.throw(_("No active ward bed to transfer from."))

	if workflow_transfer_required(leave_from, service_unit):
		request = create_transfer_request(
			inpatient_record,
			leave_from,
			service_unit,
			check_in,
			transfer_reason=transfer_reason,
			suitability_override_reason=suitability_override_reason,
		)
		return {
			"transfer_request": request.name,
			"message": _(
				"Transfer request {0} submitted. Occupancy updates when the workflow completes."
			).format(frappe.bold(request.name)),
		}

	_validate_transfer_suitability(inpatient_record, service_unit, suitability_override_reason)
	sequence_exempt = departing_active_procedure_bed(inpatient_record, leave_from)
	if active_procedure_bed(inpatient_record) == leave_from:
		_release_held_ward_beds(
			inpatient_record,
			check_in,
			keep_service_unit=service_unit,
		)
	if leave_from:
		patient_leave_service_unit(inpatient_record, check_in, leave_from)
	transfer_patient(
		inpatient_record,
		service_unit,
		check_in,
		suitability_override_reason=suitability_override_reason,
	)
	record_transfer_history(
		inpatient_record,
		leave_from,
		service_unit,
		check_in,
		transfer_reason=transfer_reason,
		sequence_exempt=sequence_exempt,
	)
	return None


def create_transfer_request(
	inpatient_record,
	from_service_unit: str,
	to_service_unit: str,
	check_in,
	*,
	transfer_reason: str | None = None,
	suitability_override_reason: str | None = None,
):
	_validate_transfer_suitability(inpatient_record, to_service_unit, suitability_override_reason)

	approval_needed = transfer_approval_required(from_service_unit, to_service_unit)
	if approval_needed:
		status = STATUS_PENDING_APPROVAL
	elif arrival_confirmation_required():
		status = STATUS_PENDING_ARRIVAL
	else:
		frappe.throw(
			_("Workflow transfer was requested but neither approval nor arrival confirmation applies.")
		)

	doc = frappe.get_doc(
		{
			"doctype": "Inpatient Transfer Request",
			"inpatient_record": inpatient_record.name,
			"patient": inpatient_record.patient,
			"from_service_unit": from_service_unit,
			"to_service_unit": to_service_unit,
			"destination_ward": resolve_board_ward(to_service_unit),
			"planned_check_in": check_in,
			"transfer_reason": (transfer_reason or "").strip() or None,
			"suitability_override_reason": (suitability_override_reason or "").strip() or None,
			"status": status,
			"requested_by": frappe.session.user,
			"requested_on": now_datetime(),
		}
	)
	doc.insert(ignore_permissions=True)
	return doc


def _lock_request_status(name: str, expected: str) -> None:
	status = frappe.db.get_value("Inpatient Transfer Request", name, "status", for_update=True)
	if status != expected:
		frappe.throw(_("This transfer request is no longer in status {0}.").format(frappe.bold(expected)))


def approve_transfer_request(name: str) -> None:
	frappe.has_permission("Inpatient Transfer Request", "write", name, throw=True)
	request = frappe.get_doc("Inpatient Transfer Request", name)
	if not user_may_act_on_destination(request.to_service_unit, request.patient):
		frappe.throw(_("You cannot approve transfers for this destination ward."), frappe.PermissionError)

	_lock_request_status(name, STATUS_PENDING_APPROVAL)
	request.reload()

	if arrival_confirmation_required():
		request.db_set(
			{
				"status": STATUS_PENDING_ARRIVAL,
				"approved_by": frappe.session.user,
				"approved_on": now_datetime(),
			}
		)
		frappe.msgprint(
			_("Transfer approved. Confirm physical arrival to complete occupancy."),
			indicator="green",
		)
		return

	request.db_set(
		{
			"approved_by": frappe.session.user,
			"approved_on": now_datetime(),
		}
	)
	request.reload()
	_complete_transfer_request(request)


def reject_transfer_request(name: str, rejection_reason: str | None = None) -> None:
	reason = (rejection_reason or "").strip()
	if not reason:
		frappe.throw(_("Rejection reason is required."))

	frappe.has_permission("Inpatient Transfer Request", "write", name, throw=True)
	request = frappe.get_doc("Inpatient Transfer Request", name)
	if not user_may_act_on_destination(request.to_service_unit, request.patient):
		frappe.throw(_("You cannot reject transfers for this destination ward."), frappe.PermissionError)

	_lock_request_status(name, STATUS_PENDING_APPROVAL)
	frappe.db.set_value(
		"Inpatient Transfer Request",
		name,
		{
			"status": STATUS_REJECTED,
			"rejected_by": frappe.session.user,
			"rejected_on": now_datetime(),
			"rejection_reason": reason,
		},
	)


def cancel_transfer_request(name: str, cancellation_reason: str | None = None) -> None:
	reason = (cancellation_reason or "").strip()
	status = frappe.db.get_value("Inpatient Transfer Request", name, "status", for_update=True)
	if status not in (STATUS_PENDING_APPROVAL, STATUS_PENDING_ARRIVAL):
		frappe.throw(_("Only pending transfer requests can be cancelled."))
	request = frappe.get_doc("Inpatient Transfer Request", name)
	if set(frappe.get_roles()).intersection(TRANSFER_ADMIN_ROLES):
		frappe.has_permission("Inpatient Transfer Request", "write", name, throw=True)
	elif not _user_may_cancel_pending_transfer(request):
		frappe.throw(_("You cannot cancel this transfer request."), frappe.PermissionError)

	updates = {
		"status": STATUS_CANCELLED,
		"completed_on": now_datetime(),
	}
	if reason:
		updates["rejection_reason"] = reason
	frappe.db.set_value("Inpatient Transfer Request", name, updates)


def _user_may_cancel_pending_transfer(request) -> bool:
	if request.requested_by == frappe.session.user:
		return True
	if user_may_act_on_destination(request.to_service_unit, request.patient):
		return True
	return user_may_act_on_source(request.from_service_unit, request.patient)


def confirm_transfer_arrival(name: str, check_in: str | None = None) -> None:
	frappe.has_permission("Inpatient Transfer Request", "write", name, throw=True)
	request = frappe.get_doc("Inpatient Transfer Request", name)
	if not user_may_act_on_destination(request.to_service_unit, request.patient):
		frappe.throw(
			_("You cannot confirm arrival for this destination ward."),
			frappe.PermissionError,
		)

	_lock_request_status(name, STATUS_PENDING_ARRIVAL)
	arrival_time = get_datetime(check_in) if check_in else now_datetime()
	request.db_set(
		{
			"planned_check_in": arrival_time,
			"arrival_confirmed_by": frappe.session.user,
			"arrival_confirmed_on": now_datetime(),
		}
	)
	request.reload()
	_complete_transfer_request(request)


def _complete_transfer_request(request) -> None:
	from healthcare.healthcare.doctype.inpatient_record.inpatient_record import (
		patient_leave_service_unit,
		transfer_patient,
	)

	inpatient_record = frappe.get_doc("Inpatient Record", request.inpatient_record)
	if not patient_on_service_unit(inpatient_record, request.from_service_unit):
		frappe.throw(
			_(
				"The patient is no longer on {0}; complete the transfer manually or cancel this request."
			).format(frappe.bold(request.from_service_unit)),
			title=_("Source Bed Changed"),
		)

	check_in = request.planned_check_in or now_datetime()
	_validate_transfer_suitability(
		inpatient_record,
		request.to_service_unit,
		request.suitability_override_reason,
	)
	sequence_exempt = departing_active_procedure_bed(inpatient_record, request.from_service_unit)
	if active_procedure_bed(inpatient_record) == request.from_service_unit:
		_release_held_ward_beds(
			inpatient_record,
			check_in,
			keep_service_unit=request.to_service_unit,
		)
	patient_leave_service_unit(inpatient_record, check_in, request.from_service_unit)
	transfer_patient(
		inpatient_record,
		request.to_service_unit,
		check_in,
		suitability_override_reason=request.suitability_override_reason,
	)
	record_transfer_history(
		inpatient_record,
		request.from_service_unit,
		request.to_service_unit,
		check_in,
		transfer_reason=request.transfer_reason,
		transfer_request=request.name,
		sequence_exempt=sequence_exempt,
	)
	request.db_set(
		{
			"status": STATUS_COMPLETED,
			"completed_on": now_datetime(),
		}
	)


def _release_held_ward_beds(inpatient_record, check_out, *, keep_service_unit: str | None = None) -> None:
	from healthcare.healthcare.doctype.inpatient_record.inpatient_record import patient_leave_service_unit

	for occupancy in inpatient_record.inpatient_occupancies:
		if occupancy.left:
			continue
		if occupancy.transferred_for_procedure:
			continue
		if occupancy.service_unit == keep_service_unit:
			continue
		patient_leave_service_unit(inpatient_record, check_out, occupancy.service_unit)
	inpatient_record.reload()


def _validate_transfer_suitability(
	inpatient_record, service_unit: str, suitability_override_reason: str | None
):
	from healthcare.healthcare.bed_management.bed_suitability import enforce_bed_suitability

	enforce_bed_suitability(
		inpatient_record,
		service_unit,
		action="Transfer",
		suitability_override_reason=suitability_override_reason,
	)


def record_procedure_transfer_history(
	inpatient_record,
	ward_bed: str,
	procedure_bed: str,
	check_in,
	*,
	transfer_reason: str | None = None,
) -> None:
	"""Record ward → procedure leg without closing the home bed occupancy (BR-06)."""
	if ward_bed == procedure_bed:
		return
	record_transfer_history(
		inpatient_record,
		ward_bed,
		procedure_bed,
		check_in,
		transfer_reason=transfer_reason,
	)


def record_transfer_history(
	inpatient_record,
	from_service_unit: str,
	to_service_unit: str,
	check_in,
	*,
	transfer_reason: str | None = None,
	transfer_request: str | None = None,
	sequence_exempt: bool = False,
) -> None:
	if is_duplicate_transfer_event(inpatient_record, from_service_unit, to_service_unit, check_in):
		return

	last = frappe.db.get_value(
		"Inpatient Transfer History",
		{"inpatient_record": inpatient_record.name},
		"name",
		order_by="completed_on desc, creation desc",
	)
	if last:
		last_row = frappe.get_doc("Inpatient Transfer History", last)
		still_at_procedure = bool(
			frappe.db.exists(
				"Inpatient Occupancy",
				{
					"parent": inpatient_record.name,
					"service_unit": from_service_unit,
					"left": 0,
					"transferred_for_procedure": 1,
				},
			)
		)
		if not sequence_exempt and not still_at_procedure and last_row.to_service_unit != from_service_unit:
			frappe.throw(
				_(
					"Transfer history is out of sequence: expected source {0} after last destination {1}."
				).format(frappe.bold(from_service_unit), frappe.bold(last_row.to_service_unit)),
				title=_("Transfer History"),
			)

	frappe.get_doc(
		{
			"doctype": "Inpatient Transfer History",
			"inpatient_record": inpatient_record.name,
			"patient": inpatient_record.patient,
			"from_service_unit": from_service_unit,
			"to_service_unit": to_service_unit,
			"transfer_reason": (transfer_reason or "").strip() or None,
			"check_in": check_in,
			"completed_on": now_datetime(),
			"transfer_request": transfer_request,
		}
	).insert(ignore_permissions=True)
