# Copyright (c) 2025, Tacten and contributors

from __future__ import annotations

import frappe
from frappe import _

from healthcare.healthcare.bed_management.ward_scope import BED_ADMIN_ROLE, user_has_bed_admin_permission

OVERRIDE_OPERATIONAL_READINESS = "Operational Readiness"
OVERRIDE_RESERVATION = "Reservation Overlap"
OVERRIDE_SUITABILITY = "Suitability"
OVERRIDE_STATUS = "Status"

BED_OVERRIDE_TYPES = (
	OVERRIDE_OPERATIONAL_READINESS,
	OVERRIDE_RESERVATION,
	OVERRIDE_SUITABILITY,
	OVERRIDE_STATUS,
)

DEFAULT_OVERRIDE_ROLES: dict[str, tuple[str, ...]] = {
	OVERRIDE_OPERATIONAL_READINESS: (BED_ADMIN_ROLE, "Healthcare Administrator"),
	OVERRIDE_RESERVATION: (BED_ADMIN_ROLE, "Healthcare Administrator"),
	OVERRIDE_SUITABILITY: (BED_ADMIN_ROLE, "Healthcare Administrator", "Physician"),
	OVERRIDE_STATUS: (BED_ADMIN_ROLE, "Healthcare Administrator"),
}


def user_may_override(override_type: str, user: str | None = None) -> bool:
	user = user or frappe.session.user
	if user_has_bed_admin_permission(user):
		return True
	roles = _roles_for_override(override_type)
	return bool(roles.intersection(frappe.get_roles(user)))


def _roles_for_override(override_type: str) -> frozenset[str]:
	row = frappe.get_all(
		"Bed Override Permission",
		filters={
			"parent": "Healthcare Settings",
			"parenttype": "Healthcare Settings",
			"override_type": override_type,
		},
		fields=["permitted_roles"],
		limit=1,
	)
	raw = (row[0].permitted_roles if row else "") or ""
	if raw.strip():
		known = frozenset(frappe.get_all("Role", pluck="name"))
		return frozenset(part.strip() for part in raw.split(",") if part.strip() in known)
	return frozenset(DEFAULT_OVERRIDE_ROLES.get(override_type, (BED_ADMIN_ROLE,)))


def assert_may_override(override_type: str, reason: str | None) -> None:
	if not (reason or "").strip():
		frappe.throw(_("An override reason is required."), title=_("Override Reason Required"))
	if not user_may_override(override_type):
		frappe.throw(_("You do not have permission to override this bed rule."), frappe.PermissionError)


def is_bed_override_active() -> bool:
	return bool(getattr(frappe.flags, "bed_management_override", False))
