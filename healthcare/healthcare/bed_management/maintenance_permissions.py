# Copyright (c) 2025, Tacten and contributors
# For license information, please see license.txt

from __future__ import annotations

import frappe

from healthcare.healthcare.bed_management.bed_maintenance import (
	MAINTENANCE_ACTIVE_STATUSES,
	MAINTENANCE_ADMIN_ROLES,
	MAINTENANCE_ASSIGN_ROLES,
	MAINTENANCE_USER_ROLE,
)


def maintenance_task_query(user: str) -> str | None:
	if user == "Administrator":
		return None
	roles = set(frappe.get_roles(user))
	if roles.intersection(MAINTENANCE_ADMIN_ROLES | MAINTENANCE_ASSIGN_ROLES):
		return None
	if MAINTENANCE_USER_ROLE not in roles:
		return None

	return f"""(
		`tabBed Maintenance Task`.assigned_to = {frappe.db.escape(user)}
		OR (`tabBed Maintenance Task`.status = 'Open' AND IFNULL(`tabBed Maintenance Task`.assigned_to, '') = '')
	)"""


def has_maintenance_task_permission(doc, ptype: str = "read", user: str | None = None) -> bool:
	user = user or frappe.session.user
	if user == "Administrator":
		return None

	roles = set(frappe.get_roles(user))
	if roles.intersection(MAINTENANCE_ADMIN_ROLES | MAINTENANCE_ASSIGN_ROLES):
		if ptype in ("read", "write"):
			return True
		return None
	if MAINTENANCE_USER_ROLE not in roles:
		return None

	if ptype == "create":
		return False
	if ptype in ("delete", "submit", "cancel"):
		return False

	if doc.assigned_to == user:
		return ptype in ("read", "write")

	if doc.status == "Open" and not doc.assigned_to:
		return ptype in ("read", "write")

	return False
