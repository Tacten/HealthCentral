# Copyright (c) 2025, Tacten and contributors

from __future__ import annotations

import frappe

from healthcare.healthcare.api.nursing_common import WardScope
from healthcare.healthcare.bed_management.ward_scope import (
	nursing_ward_scope_applies,
	user_may_view_service_unit,
	ward_scoped_inpatient_record_names,
)


def get_inpatient_record_permission_query_conditions(user: str) -> str:
	if not nursing_ward_scope_applies(user):
		return ""

	names = ward_scoped_inpatient_record_names(user)
	if not names:
		return "1=0"
	escaped = ", ".join(frappe.db.escape(name) for name in names)
	return f"(`tabInpatient Record`.name in ({escaped}))"


def has_inpatient_record_permission(doc, ptype: str = "read", user: str | None = None) -> bool | None:
	user = user or frappe.session.user
	if not nursing_ward_scope_applies(user):
		return True

	if isinstance(doc, str):
		name = doc
	else:
		name = doc.name

	patient = frappe.db.get_value("Inpatient Record", name, "patient")
	if not patient:
		return False
	return bool(WardScope(user).allows(patient))


def _healthcare_service_unit_ward_query(user: str) -> str:
	if not nursing_ward_scope_applies(user):
		return ""

	units = list(WardScope(user).units())
	if not units:
		return "1=0"
	escaped = ", ".join(frappe.db.escape(unit) for unit in units)
	return (
		f"(`tabHealthcare Service Unit`.inpatient_occupancy = 0 "
		f"OR `tabHealthcare Service Unit`.name in ({escaped}))"
	)


def get_healthcare_service_unit_permission_query_conditions(user: str) -> str:
	from healthcare.healthcare.bed_management.housekeeping_permissions import (
		housekeeping_service_unit_query,
	)

	parts = []
	housekeeping = housekeeping_service_unit_query(user)
	if housekeeping:
		parts.append(f"({housekeeping})")
	ward = _healthcare_service_unit_ward_query(user)
	if ward:
		parts.append(f"({ward})")
	if not parts:
		return ""
	if len(parts) == 1:
		return parts[0]
	return " OR ".join(parts)


def _has_healthcare_service_unit_ward_permission(
	doc, ptype: str = "read", user: str | None = None
) -> bool | None:
	user = user or frappe.session.user
	if not nursing_ward_scope_applies(user):
		return True
	name = doc if isinstance(doc, str) else doc.name
	if not frappe.db.get_value("Healthcare Service Unit", name, "inpatient_occupancy"):
		return True
	return user_may_view_service_unit(name, user=user)


def has_healthcare_service_unit_permission(doc, ptype: str = "read", user: str | None = None) -> bool | None:
	from healthcare.healthcare.bed_management.housekeeping_permissions import (
		has_housekeeping_service_unit_permission,
	)

	housekeeping = has_housekeeping_service_unit_permission(doc, ptype, user)
	if housekeeping is not None:
		return housekeeping
	return _has_healthcare_service_unit_ward_permission(doc, ptype, user)
