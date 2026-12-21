# Copyright (c) 2025, Tacten and contributors
# For license information, please see license.txt

from __future__ import annotations

from dataclasses import dataclass

import frappe
from frappe import _
from frappe.exceptions import ValidationError

DISCHARGE_BARRIER_OVERRIDE_ROLES = frozenset({"Healthcare Administrator", "System Manager", "Physician"})


class DischargeBarrierError(ValidationError):
	pass


@dataclass(frozen=True)
class DischargeBarrier:
	code: str
	title: str
	message: str


def _settings() -> frappe._dict:
	return frappe.get_cached_doc("Healthcare Settings")


def user_may_override_discharge_barriers() -> bool:
	return bool(set(frappe.get_roles()).intersection(DISCHARGE_BARRIER_OVERRIDE_ROLES))


def collect_discharge_barriers(inpatient_record) -> list[DischargeBarrier]:
	barriers = list(_stock_discharge_barriers(inpatient_record))

	if _settings().discharge_barrier_patient_at_procedure:
		barrier = _patient_at_procedure_barrier(inpatient_record)
		if barrier:
			barriers.append(barrier)

	return barriers


def enforce_discharge_barriers(inpatient_record, *, override_reason: str | None = None) -> None:
	barriers = collect_discharge_barriers(inpatient_record)
	if not barriers:
		return

	reason = (override_reason or "").strip()
	if reason and user_may_override_discharge_barriers():
		_record_discharge_barrier_override(inpatient_record, barriers, reason)
		return

	_run_stock_discharge_validators(inpatient_record)
	_enforce_procedure_barrier(inpatient_record)


def _stock_discharge_barriers(inpatient_record) -> list[DischargeBarrier]:
	from healthcare.healthcare.doctype.inpatient_record.inpatient_record import (
		validate_incomplete_service_requests,
		validate_inpatient_invoicing,
	)
	from healthcare.healthcare.utils import validate_nursing_tasks

	validators = (
		("mandatory_nursing_tasks", _("Mandatory Nursing Tasks"), validate_nursing_tasks),
		("unbilled_services", _("Unbilled Services"), validate_inpatient_invoicing),
		("pending_service_requests", _("Incomplete Service Requests"), validate_incomplete_service_requests),
	)
	barriers: list[DischargeBarrier] = []
	for code, title, validator in validators:
		barrier = _barrier_from_validator(inpatient_record, code, title, validator)
		if barrier:
			barriers.append(barrier)
	return barriers


def _barrier_from_validator(inpatient_record, code: str, title: str, validator) -> DischargeBarrier | None:
	try:
		validator(inpatient_record)
	except ValidationError as exc:
		message = exc.args[0] if exc.args else str(exc)
		return DischargeBarrier(code=code, title=title, message=message)
	return None


def _run_stock_discharge_validators(inpatient_record) -> None:
	from healthcare.healthcare.doctype.inpatient_record.inpatient_record import (
		validate_incomplete_service_requests,
		validate_inpatient_invoicing,
	)
	from healthcare.healthcare.utils import validate_nursing_tasks

	validate_nursing_tasks(inpatient_record)
	validate_inpatient_invoicing(inpatient_record)
	validate_incomplete_service_requests(inpatient_record)


def _enforce_procedure_barrier(inpatient_record) -> None:
	if not _settings().discharge_barrier_patient_at_procedure:
		return
	barrier = _patient_at_procedure_barrier(inpatient_record)
	if not barrier:
		return
	frappe.throw(
		barrier.message,
		DischargeBarrierError,
		title=barrier.title,
		is_minimizable=True,
	)


def _patient_at_procedure_barrier(inpatient_record) -> DischargeBarrier | None:
	from healthcare.healthcare.bed_management.procedure_hold import open_procedure_service_units

	procedure_units = open_procedure_service_units(inpatient_record)
	if not procedure_units:
		return None

	labels = ", ".join(procedure_units)
	return DischargeBarrier(
		code="patient_at_procedure",
		title=_("Patient at Procedure Location"),
		message=_(
			"The patient is still recorded at {0}. Return from procedure or reassign beds before discharge."
		).format(labels),
	)


def _record_discharge_barrier_override(
	inpatient_record, barriers: list[DischargeBarrier], reason: str
) -> None:
	service_unit = _primary_open_bed(inpatient_record)
	if not service_unit:
		frappe.throw(_("No active bed occupancy to audit for discharge override."))

	frappe.get_doc(
		{
			"doctype": "Bed Allocation Audit",
			"inpatient_record": inpatient_record.name,
			"patient": inpatient_record.patient,
			"service_unit": service_unit,
			"action": "Discharge Barrier Override",
			"suitability_override": 1,
			"override_reason": reason,
			"suitability_findings": frappe.as_json(
				[{"code": barrier.code, "title": barrier.title} for barrier in barriers]
			),
			"allocated_by": frappe.session.user,
			"allocated_on": frappe.utils.now_datetime(),
		}
	).insert(ignore_permissions=True)


@frappe.whitelist()
def preview_discharge_barriers(inpatient_record: str) -> list[dict]:
	frappe.has_permission("Inpatient Record", "read", inpatient_record, throw=True)
	doc = frappe.get_doc("Inpatient Record", inpatient_record)
	return [
		{"code": barrier.code, "title": barrier.title, "message": barrier.message}
		for barrier in collect_discharge_barriers(doc)
	]


def _primary_open_bed(inpatient_record) -> str | None:
	for row in inpatient_record.inpatient_occupancies:
		if not row.left and not row.transferred_for_procedure:
			return row.service_unit
	for row in inpatient_record.inpatient_occupancies:
		if not row.left:
			return row.service_unit
	return None
