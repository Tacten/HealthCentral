# Copyright (c) 2025, Tacten and contributors

from __future__ import annotations

import frappe
from frappe import _

from healthcare.healthcare.api.bed_board import display_readiness_for_board
from healthcare.healthcare.bed_management.operational_readiness import (
	VACANT,
	is_bed_in_open_allocatable_pool,
)
from healthcare.healthcare.bed_management.ward_scope import (
	nursing_ward_scope_applies,
	user_may_view_service_unit,
)


def _bed_row_fields() -> list[str]:
	return [
		"name",
		"healthcare_service_unit_name",
		"operational_readiness",
		"occupancy_status",
		"bed_category",
		"isolation_level",
		"gender_suitability",
		"oxygen_available",
		"ventilator_available",
		"service_unit_type",
		"company",
	]


def _build_picker_bed_row(bed: dict, *, patient: str | None) -> dict:
	operational = bed.get("operational_readiness") or VACANT
	occupancy_status = bed.get("occupancy_status")
	allocatable = is_bed_in_open_allocatable_pool(
		bed["name"],
		operational_state=operational,
		occupancy_status=occupancy_status,
		patient=patient,
	)
	row = {
		"service_unit": bed["name"],
		"label": bed.get("healthcare_service_unit_name") or bed["name"],
		"operational_readiness": operational,
		"occupancy_status": occupancy_status,
		"bed_category": bed.get("bed_category") or "General",
		"isolation_level": bed.get("isolation_level") or "None",
		"gender_suitability": bed.get("gender_suitability") or "Any",
		"oxygen_available": bool(bed.get("oxygen_available")),
		"ventilator_available": bool(bed.get("ventilator_available")),
		"service_unit_type": bed.get("service_unit_type"),
		"allocatable": allocatable,
		"occupancy": None,
	}
	row["display_readiness"] = display_readiness_for_board(
		{
			"operational_readiness": operational,
			"occupancy_status": occupancy_status,
			"occupancy": row["occupancy"],
			"reservation": None,
		}
	)
	return row


@frappe.whitelist()
def get_bed_allocation_picker(patient: str, company: str, service_unit_type: str | None = None) -> dict:
	"""Beds for admit/transfer visual picker (allocatable pool + attribute metadata)."""
	frappe.has_permission("Healthcare Service Unit", "read", throw=True)
	if not patient:
		frappe.throw(_("Patient is required."), title=_("Invalid Request"))

	filters = {"is_group": 0, "inpatient_occupancy": 1}
	if company:
		filters["company"] = company
	if service_unit_type:
		filters["service_unit_type"] = service_unit_type

	beds = frappe.get_all(
		"Healthcare Service Unit", filters=filters, fields=_bed_row_fields(), order_by="name asc"
	)
	if nursing_ward_scope_applies():
		beds = [bed for bed in beds if user_may_view_service_unit(bed["name"])]
	rows = [_build_picker_bed_row(bed, patient=patient) for bed in beds]
	allocatable_count = sum(1 for row in rows if row["allocatable"])
	return {
		"beds": rows,
		"total": len(rows),
		"allocatable_count": allocatable_count,
		"service_unit_type": service_unit_type,
	}


@frappe.whitelist()
def get_service_unit_type_capacity(patient: str, company: str) -> list[dict]:
	"""Per bed-type counts for scheduling UI (e.g. ICU 3/8 allocatable)."""
	frappe.has_permission("Healthcare Service Unit", "read", throw=True)
	if not patient:
		return []

	hsu = frappe.qb.DocType("Healthcare Service Unit")
	sut = frappe.qb.DocType("Healthcare Service Unit Type")
	rows = (
		frappe.qb.from_(hsu)
		.inner_join(sut)
		.on(hsu.service_unit_type == sut.name)
		.select(hsu.service_unit_type, sut.service_unit_type.as_("label"))
		.where(hsu.is_group == 0)
		.where(hsu.inpatient_occupancy == 1)
		.distinct()
	)
	if company:
		rows = rows.where(hsu.company == company)

	capacity: list[dict] = []
	for row in rows.run(as_dict=True):
		bed_type = row.service_unit_type
		if not bed_type:
			continue
		picker = get_bed_allocation_picker(patient, company, bed_type)
		capacity.append(
			{
				"service_unit_type": bed_type,
				"label": row.label or bed_type,
				"total": picker["total"],
				"allocatable_count": picker["allocatable_count"],
			}
		)
	capacity.sort(key=lambda item: (item.get("label") or "").lower())
	return capacity
