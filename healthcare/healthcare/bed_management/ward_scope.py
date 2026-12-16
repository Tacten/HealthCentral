# Copyright (c) 2025, Tacten and contributors

from __future__ import annotations

import frappe

from healthcare.healthcare.api.nursing_common import WardScope

BED_ADMIN_ROLE = "Bed Management Administrator"
CLINICAL_ROLES_EXEMPT_FROM_WARD_SCOPE = frozenset(
	{"Physician", "Healthcare Administrator", "System Manager", BED_ADMIN_ROLE}
)


def user_has_bed_admin_permission(user: str | None = None) -> bool:
	user = user or frappe.session.user
	return BED_ADMIN_ROLE in frappe.get_roles(user)


def nursing_ward_scope_applies(user: str | None = None) -> bool:
	"""Ward assignment limits nursing users; physicians keep clinical permissions."""
	user = user or frappe.session.user
	roles = set(frappe.get_roles(user))
	if roles.intersection(CLINICAL_ROLES_EXEMPT_FROM_WARD_SCOPE):
		return False
	if "Nursing User" not in roles:
		return False
	return WardScope(user).restricted()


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


def ward_scoped_inpatient_record_names(user: str | None = None) -> list[str]:
	"""Open admissions with a current bed in the nurse's assigned units."""
	user = user or frappe.session.user
	units = list(WardScope(user).units())
	if not units:
		return []
	return frappe.get_all(
		"Inpatient Occupancy",
		filters={"service_unit": ["in", units], "left": 0},
		pluck="parent",
		distinct=True,
	)


def user_may_view_service_unit(service_unit: str | None, user: str | None = None) -> bool:
	user = user or frappe.session.user
	if user_has_bed_admin_permission(user) or "Healthcare Administrator" in frappe.get_roles(user):
		return True
	scope = WardScope(user)
	if not scope.restricted():
		return True
	if service_unit in scope.units():
		return True
	ward = resolve_board_ward(service_unit)
	return bool(ward and ward in scope.units())
