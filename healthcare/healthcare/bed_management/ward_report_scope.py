# Copyright (c) 2025, Tacten and contributors

from __future__ import annotations

import frappe

from healthcare.healthcare.api.nursing_common import WardScope

HOSPITAL_WIDE_REPORT_ROLES = frozenset(
	{
		"Healthcare Administrator",
		"System Manager",
		"Report Manager",
		"Bed Management Administrator",
	}
)


def user_has_hospital_wide_report_scope(user: str | None = None) -> bool:
	user = user or frappe.session.user
	return bool(HOSPITAL_WIDE_REPORT_ROLES.intersection(frappe.get_roles(user)))


def nursing_ward_report_scope_applies(user: str | None = None) -> bool:
	user = user or frappe.session.user
	if user_has_hospital_wide_report_scope(user):
		return False
	roles = set(frappe.get_roles(user))
	if "Nursing User" not in roles:
		return False
	return WardScope(user).restricted()


def beds_in_ward_subtree(ward: str) -> set[str]:
	from frappe.utils.nestedset import get_descendants_of

	names = {ward}
	names.update(get_descendants_of("Healthcare Service Unit", ward, ignore_permissions=True))
	return names


def resolve_board_ward(service_unit: str | None) -> str | None:
	if not service_unit:
		return None
	unit = frappe.db.get_value(
		"Healthcare Service Unit",
		service_unit,
		["name", "is_group", "parent_healthcare_service_unit"],
		as_dict=True,
	)
	if not unit:
		return None
	if unit.is_group:
		return unit.name

	parent = unit.parent_healthcare_service_unit
	while parent:
		parent_doc = frappe.db.get_value(
			"Healthcare Service Unit",
			parent,
			["name", "is_group", "parent_healthcare_service_unit"],
			as_dict=True,
		)
		if not parent_doc:
			break
		if parent_doc.is_group:
			return parent_doc.name
		parent = parent_doc.parent_healthcare_service_unit
	return service_unit


def bed_is_in_scope(service_unit: str, allowed_units: set[str]) -> bool:
	if service_unit in allowed_units:
		return True
	ward = resolve_board_ward(service_unit)
	return bool(ward and ward in allowed_units)


def active_inpatient_bed_filters(*, company: str | None = None) -> dict:
	filters: dict = {"inpatient_occupancy": 1, "is_group": 0}
	if company:
		filters["company"] = company
	if frappe.get_meta("Healthcare Service Unit").has_field("bed_unit_deactivated"):
		filters["bed_unit_deactivated"] = 0
	return filters


def get_report_bed_names(
	*,
	user: str | None = None,
	company: str | None = None,
	ward: str | None = None,
) -> list[str]:
	"""Inpatient bed population for reports (excludes groups and deactivated beds)."""
	user = user or frappe.session.user
	previous_user = frappe.session.user
	if user != previous_user:
		frappe.set_user(user)
	try:
		filters = active_inpatient_bed_filters(company=company)
		beds = frappe.get_all("Healthcare Service Unit", filters=filters, pluck="name")
		if ward:
			allowed = beds_in_ward_subtree(ward)
			beds = [name for name in beds if name in allowed]

		if nursing_ward_report_scope_applies(user):
			allowed = set(WardScope(user).units())
			if not allowed:
				return []
			beds = [name for name in beds if bed_is_in_scope(name, allowed)]

		return beds
	finally:
		if user != previous_user:
			frappe.set_user(previous_user)
