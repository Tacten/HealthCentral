# Copyright (c) 2025, Tacten and contributors

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import now_datetime

from healthcare.healthcare.bed_management.operational_readiness import (
	CLEANING,
	READY,
	VACANT,
	record_status_history,
	validate_transition,
)


def post_discharge_cleaning_required() -> bool:
	"""When enabled, discharged beds enter Cleaning instead of immediate Ready/Vacant."""
	return bool(frappe.db.get_single_value("Healthcare Settings", "bed_post_discharge_cleaning_required"))


def release_target_after_discharge() -> str:
	if frappe.db.get_single_value("Healthcare Settings", "bed_restrict_allocatable_to_vacant"):
		return VACANT
	return READY


def set_operational_readiness_after_discharge(
	service_unit: str, *, inpatient_record: str | None = None
) -> None:
	from_state = (
		frappe.db.get_value("Healthcare Service Unit", service_unit, "operational_readiness") or VACANT
	)
	if post_discharge_cleaning_required():
		to_state = CLEANING
	else:
		to_state = release_target_after_discharge()

	if from_state == to_state:
		if post_discharge_cleaning_required():
			create_bed_housekeeping_task(service_unit, inpatient_record=inpatient_record)
		return

	validate_transition(from_state, to_state)
	doc = frappe.get_doc("Healthcare Service Unit", service_unit)
	doc.operational_readiness = to_state
	doc.flags.via_operational_readiness_transition = True
	doc.flags.transition_reason = _("Patient discharge completed.")
	doc.save(ignore_permissions=True)
	record_status_history(
		service_unit,
		from_state,
		to_state,
		reason=_("Post-discharge turnaround."),
	)

	if to_state == CLEANING:
		create_bed_housekeeping_task(service_unit, inpatient_record=inpatient_record)


def create_bed_housekeeping_task(service_unit: str, *, inpatient_record: str | None = None) -> str | None:
	if frappe.db.exists(
		"Bed Housekeeping Task",
		{"service_unit": service_unit, "status": "Open", "task_type": "Post-Discharge Cleaning"},
	):
		return None

	task = frappe.get_doc(
		{
			"doctype": "Bed Housekeeping Task",
			"service_unit": service_unit,
			"task_type": "Post-Discharge Cleaning",
			"status": "Open",
			"inpatient_record": inpatient_record,
			"requested_on": now_datetime(),
		}
	)
	task.insert(ignore_permissions=True)
	return task.name


def mark_bed_ready_after_cleaning(service_unit: str) -> None:
	from_state = (
		frappe.db.get_value("Healthcare Service Unit", service_unit, "operational_readiness") or VACANT
	)
	if from_state != CLEANING:
		return

	to_state = release_target_after_discharge()
	validate_transition(from_state, to_state)
	doc = frappe.get_doc("Healthcare Service Unit", service_unit)
	doc.operational_readiness = to_state
	doc.flags.via_operational_readiness_transition = True
	doc.flags.transition_reason = _("Post-discharge cleaning completed.")
	doc.save(ignore_permissions=True)
	record_status_history(
		service_unit,
		from_state,
		to_state,
		reason=_("Housekeeping marked cleaning complete."),
	)


def complete_open_cleaning_task(service_unit: str) -> None:
	for name in frappe.get_all(
		"Bed Housekeeping Task",
		filters={
			"service_unit": service_unit,
			"status": "Open",
			"task_type": "Post-Discharge Cleaning",
		},
		pluck="name",
	):
		frappe.db.set_value(
			"Bed Housekeeping Task",
			name,
			{"status": "Completed", "completed_on": now_datetime()},
			update_modified=True,
		)
	mark_bed_ready_after_cleaning(service_unit)
