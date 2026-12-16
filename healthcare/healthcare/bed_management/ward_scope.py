# Copyright (c) 2025, Tacten and contributors

from __future__ import annotations

import frappe

from healthcare.healthcare.api.nursing_common import WardScope

TRANSPORT_ADMIN_ROLES = frozenset({"Healthcare Administrator", "System Manager"})


def resolve_board_ward(service_unit: str | None) -> str | None:
	"""Nearest ancestor Healthcare Service Unit that is a group (ward)."""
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


def user_may_view_service_unit(service_unit: str | None, user: str | None = None) -> bool:
	user = user or frappe.session.user
	if set(frappe.get_roles(user)).intersection(TRANSPORT_ADMIN_ROLES):
		return True
	scope = WardScope(user)
	if not scope.restricted():
		return True
	ward = resolve_board_ward(service_unit)
	if not ward:
		return False
	return ward in scope.units() or service_unit in scope.units()
