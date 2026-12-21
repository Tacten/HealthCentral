# Copyright (c) 2025, Tacten and contributors

from __future__ import annotations

from dataclasses import dataclass

import frappe
from frappe import _
from frappe.utils import cint, get_link_to_form

DISCHARGE_BARRIER_OVERRIDE_ROLES = frozenset({"Healthcare Administrator", "System Manager", "Physician"})


class DischargeBarrierError(frappe.ValidationError):
	pass


@dataclass(frozen=True)
class DischargeBarrier:
	code: str
	title: str
	message: str


def _settings() -> frappe._dict:
	return frappe.get_cached_doc("Healthcare Settings")


def _barrier_enabled(fieldname: str, *, default: int = 1) -> bool:
	value = _settings().get(fieldname)
	if value in (None, ""):
		return bool(default)
	return bool(cint(value))


def user_may_override_discharge_barriers() -> bool:
	return bool(set(frappe.get_roles()).intersection(DISCHARGE_BARRIER_OVERRIDE_ROLES))


def collect_discharge_barriers(inpatient_record) -> list[DischargeBarrier]:
	settings = _settings()
	barriers: list[DischargeBarrier] = []

	if (
		_barrier_enabled("discharge_barrier_unbilled_services")
		and not settings.allow_discharge_despite_unbilled_services
	):
		barrier = _unbilled_services_barrier(inpatient_record)
		if barrier:
			barriers.append(barrier)

	if (
		_barrier_enabled("discharge_barrier_pending_services")
		and not settings.allow_discharge_despite_pending_healthcare_services
	):
		barrier = _pending_service_requests_barrier(inpatient_record)
		if barrier:
			barriers.append(barrier)

	if settings.validate_nursing_checklists and _barrier_enabled("discharge_barrier_mandatory_nursing_tasks"):
		barrier = _mandatory_nursing_tasks_barrier(inpatient_record)
		if barrier:
			barriers.append(barrier)

	if _barrier_enabled("discharge_barrier_patient_at_procedure"):
		barrier = _patient_at_procedure_barrier(inpatient_record)
		if barrier:
			barriers.append(barrier)

	return barriers


_HTML_MESSAGE_BARRIER_CODES = frozenset({"pending_service_requests", "mandatory_nursing_tasks"})


def _barrier_html_line(barrier: DischargeBarrier) -> str:
	title = frappe.utils.escape_html(barrier.title)
	if barrier.code in _HTML_MESSAGE_BARRIER_CODES:
		message = barrier.message
	else:
		message = frappe.utils.escape_html(barrier.message)
	return f"<li><strong>{title}</strong>: {message}</li>"


def enforce_discharge_barriers(inpatient_record, *, override_reason: str | None = None) -> None:
	barriers = collect_discharge_barriers(inpatient_record)
	if not barriers:
		return

	reason = (override_reason or "").strip()
	if reason and user_may_override_discharge_barriers():
		_record_discharge_barrier_override(inpatient_record, barriers, reason)
		return

	lines = "".join(_barrier_html_line(barrier) for barrier in barriers)
	frappe.throw(
		_("Discharge cannot be completed until these barriers are resolved:{0}").format(f"<ul>{lines}</ul>"),
		DischargeBarrierError,
		title=_("Discharge Barriers"),
		is_minimizable=True,
		wide=True,
	)


def _unbilled_services_barrier(inpatient_record) -> DischargeBarrier | None:
	from healthcare.healthcare.doctype.inpatient_record.inpatient_record import get_pending_invoices

	pending_invoices = get_pending_invoices(inpatient_record)
	if not pending_invoices:
		return None

	parts = [f"{doctype}: {names}" for doctype, names in pending_invoices.items()]
	return DischargeBarrier(
		code="unbilled_services",
		title=_("Unbilled Services"),
		message=", ".join(parts),
	)


def _pending_service_requests_barrier(inpatient_record) -> DischargeBarrier | None:
	filters = {
		"patient": inpatient_record.patient,
		"inpatient_record": inpatient_record.name,
		"docstatus": 1,
		"status": ["not in", ["Completed"]],
	}
	service_requests = frappe.db.get_list("Service Request", filters=filters, pluck="name")
	if not service_requests:
		return None

	links = ", ".join(get_link_to_form("Service Request", name) for name in service_requests)
	return DischargeBarrier(
		code="pending_service_requests",
		title=_("Incomplete Service Requests"),
		message=links,
	)


def _mandatory_nursing_tasks_barrier(inpatient_record) -> DischargeBarrier | None:
	tasks = frappe.get_all(
		"Nursing Task",
		filters={
			"reference_name": inpatient_record.name,
			"mandatory": 1,
			"status": ["not in", ["Completed", "Cancelled"]],
		},
		pluck="name",
	)
	if not tasks:
		return None

	links = ", ".join(get_link_to_form("Nursing Task", name) for name in tasks)
	return DischargeBarrier(
		code="mandatory_nursing_tasks",
		title=_("Mandatory Nursing Tasks"),
		message=links,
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
