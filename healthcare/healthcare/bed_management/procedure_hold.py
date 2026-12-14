# Copyright (c) 2025, Tacten and contributors

from __future__ import annotations

import frappe
from frappe import _

from healthcare.healthcare.bed_management.operational_readiness import (
	HELD_FOR_RETURN,
	READY,
	VACANT,
	record_status_history,
	validate_transition,
)


def open_home_bed_service_units(inpatient_record) -> list[str]:
	units: list[str] = []
	for row in inpatient_record.inpatient_occupancies:
		if row.left or row.transferred_for_procedure:
			continue
		if row.service_unit and row.service_unit not in units:
			units.append(row.service_unit)
	return units


def open_procedure_service_units(inpatient_record) -> list[str]:
	return [
		row.service_unit
		for row in inpatient_record.inpatient_occupancies
		if not row.left and row.transferred_for_procedure and row.service_unit
	]


def patient_at_procedure(inpatient_record_name: str) -> bool:
	return bool(open_procedure_service_units(frappe.get_doc("Inpatient Record", inpatient_record_name)))


def patient_may_return_to_held_bed(patient: str, service_unit: str) -> bool:
	inpatient_record = frappe.db.get_value("Patient", patient, "inpatient_record")
	if not inpatient_record:
		return False
	operational_state = frappe.db.get_value("Healthcare Service Unit", service_unit, "operational_readiness")
	if operational_state != HELD_FOR_RETURN:
		return False
	return bool(
		frappe.db.exists(
			"Inpatient Occupancy",
			{
				"parent": inpatient_record,
				"service_unit": service_unit,
				"left": 0,
				"transferred_for_procedure": 0,
			},
		)
	)


def set_operational_readiness_system(service_unit: str, to_state: str, *, reason: str | None = None) -> None:
	doc = frappe.get_doc("Healthcare Service Unit", service_unit)
	from_state = doc.operational_readiness or VACANT
	if from_state == to_state:
		return
	validate_transition(from_state, to_state)
	doc.operational_readiness = to_state
	doc.flags.via_operational_readiness_transition = True
	doc.flags.transition_reason = reason
	doc.save(ignore_permissions=True)
	record_status_history(service_unit, from_state, to_state, reason=reason)


def apply_held_for_return_on_home_beds(inpatient_record, *, reason: str | None = None) -> None:
	reason = reason or _("Patient transferred for procedure.")
	for service_unit in open_home_bed_service_units(inpatient_record):
		set_operational_readiness_system(service_unit, HELD_FOR_RETURN, reason=reason)


def release_held_for_return(
	service_unit: str,
	*,
	reason: str,
	inpatient_record: str | None = None,
) -> None:
	operational_state = frappe.db.get_value("Healthcare Service Unit", service_unit, "operational_readiness")
	if operational_state != HELD_FOR_RETURN:
		return

	target = READY
	if frappe.db.get_single_value("Healthcare Settings", "bed_restrict_allocatable_to_vacant"):
		target = VACANT

	detail = reason
	if inpatient_record:
		detail = _("{0} (Inpatient Record {1})").format(reason, inpatient_record)

	set_operational_readiness_system(service_unit, target, reason=detail)


def close_procedure_occupancies(inpatient_record, check_out) -> list[str]:
	closed: list[str] = []
	for row in inpatient_record.inpatient_occupancies:
		if row.left or not row.transferred_for_procedure:
			continue
		row.left = 1
		row.check_out = check_out
		closed.append(row.service_unit)
	return closed


def complete_procedure_return_to_home(inpatient_record, home_bed: str, check_in) -> list[str]:
	closed_procedure_units = close_procedure_occupancies(inpatient_record, check_in)
	release_held_for_return(
		home_bed,
		reason=_("Patient returned to home bed from procedure."),
		inpatient_record=inpatient_record.name,
	)
	return closed_procedure_units


def complete_procedure_reassignment(
	inpatient_record, check_in, *, destination_service_unit: str
) -> list[str]:
	home_beds = open_home_bed_service_units(inpatient_record)
	closed_procedure_units = close_procedure_occupancies(inpatient_record, check_in)
	for home_bed in home_beds:
		release_held_for_return(
			home_bed,
			reason=_("Home bed hold released after reassignment from procedure."),
			inpatient_record=inpatient_record.name,
		)
		for row in inpatient_record.inpatient_occupancies:
			if (
				not row.left
				and not row.transferred_for_procedure
				and row.service_unit == home_bed
			):
				row.left = 1
				row.check_out = check_in
	return closed_procedure_units + home_beds


def vacate_procedure_units_if_clear(closed_units: list[str], inpatient_record_name: str) -> None:
	for service_unit in closed_units:
		if frappe.db.get_value("Healthcare Service Unit", service_unit, "inpatient_occupancy"):
			if not service_unit_occupied_by_other_patients(service_unit, inpatient_record_name):
				frappe.db.set_value("Healthcare Service Unit", service_unit, "occupancy_status", "Vacant")


def service_unit_occupied_by_other_patients(service_unit: str, inpatient_record_name: str) -> bool:
	from healthcare.healthcare.bed_management.operational_readiness import (
		has_active_emergency_occupancy,
	)

	if has_active_emergency_occupancy(service_unit):
		return True
	return bool(
		frappe.db.exists(
			"Inpatient Occupancy",
			{
				"service_unit": service_unit,
				"left": 0,
				"parenttype": "Inpatient Record",
				"parent": ["!=", inpatient_record_name],
			},
		)
	)
