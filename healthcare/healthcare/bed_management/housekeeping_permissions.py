# Copyright (c) 2025, Tacten and contributors
# For license information, please see license.txt

from __future__ import annotations

import frappe

from healthcare.healthcare.bed_management.housekeeping_task import (
	HOUSEKEEPING_ACTIVE_STATUSES,
	HOUSEKEEPING_ADMIN_ROLES,
	HOUSEKEEPING_ASSIGN_ROLES,
	HOUSEKEEPING_ROLE,
)


def housekeeping_task_query(user: str) -> str | None:
	if user == "Administrator":
		return None
	roles = set(frappe.get_roles(user))
	if roles.intersection(HOUSEKEEPING_ADMIN_ROLES | HOUSEKEEPING_ASSIGN_ROLES):
		return None
	if HOUSEKEEPING_ROLE not in roles:
		return None

	return f"""(
		`tabBed Housekeeping Task`.assigned_to = {frappe.db.escape(user)}
		OR (`tabBed Housekeeping Task`.status = 'Open' AND IFNULL(`tabBed Housekeeping Task`.assigned_to, '') = '')
	)"""


def has_housekeeping_task_permission(doc, ptype: str = "read", user: str | None = None) -> bool:
	user = user or frappe.session.user
	if user == "Administrator":
		return None

	roles = set(frappe.get_roles(user))
	if roles.intersection(HOUSEKEEPING_ADMIN_ROLES | HOUSEKEEPING_ASSIGN_ROLES):
		if ptype in ("read", "write"):
			return True
		return None
	if HOUSEKEEPING_ROLE not in roles:
		return None

	if ptype == "create":
		return False
	if ptype in ("delete", "submit", "cancel"):
		return False

	if doc.status == "Open" and not doc.assigned_to:
		return ptype in ("read", "write")

	if doc.assigned_to == user:
		return ptype in ("read", "write")

	return False


def housekeeping_service_unit_query(user: str) -> str | None:
	"""Bed context for assigned housekeeping work only."""
	if user == "Administrator":
		return None
	roles = set(frappe.get_roles(user))
	if roles.intersection(HOUSEKEEPING_ADMIN_ROLES | HOUSEKEEPING_ASSIGN_ROLES):
		return None
	if HOUSEKEEPING_ROLE not in roles:
		return None

	active = ", ".join(frappe.db.escape(status) for status in HOUSEKEEPING_ACTIVE_STATUSES)
	escaped_user = frappe.db.escape(user)
	return f"""`tabHealthcare Service Unit`.name IN (
		SELECT service_unit
		FROM `tabBed Housekeeping Task`
		WHERE status IN ({active})
			AND (
				assigned_to = {escaped_user}
				OR (
					status = 'Open'
					AND IFNULL(assigned_to, '') = ''
				)
			)
	)"""


def has_housekeeping_service_unit_permission(doc, ptype: str = "read", user: str | None = None) -> bool:
	user = user or frappe.session.user
	if user == "Administrator":
		return None

	roles = set(frappe.get_roles(user))
	if roles.intersection(HOUSEKEEPING_ADMIN_ROLES | HOUSEKEEPING_ASSIGN_ROLES):
		return None

	from healthcare.healthcare.bed_management.bed_maintenance import (
		MAINTENANCE_ACTIVE_STATUSES,
		MAINTENANCE_USER_ROLE,
	)

	if MAINTENANCE_USER_ROLE in roles:
		if ptype != "read":
			return False
		from healthcare.healthcare.bed_management.operational_readiness import is_inpatient_bed

		if is_inpatient_bed(doc.name):
			return True
		if frappe.db.exists(
			"Bed Maintenance Task",
			{
				"service_unit": doc.name,
				"status": ["in", list(MAINTENANCE_ACTIVE_STATUSES)],
				"assigned_to": user,
			},
		):
			return True
		if frappe.db.exists(
			"Bed Maintenance Task",
			{
				"service_unit": doc.name,
				"status": "Open",
				"assigned_to": ["is", "not set"],
			},
		):
			return True

	if HOUSEKEEPING_ROLE not in roles:
		return None

	if ptype != "read":
		return False

	active = list(HOUSEKEEPING_ACTIVE_STATUSES)
	if frappe.db.exists(
		"Bed Housekeeping Task",
		{"service_unit": doc.name, "status": ["in", active], "assigned_to": user},
	):
		return True

	return bool(
		frappe.db.exists(
			"Bed Housekeeping Task",
			{
				"service_unit": doc.name,
				"status": "Open",
				"assigned_to": ["is", "not set"],
			},
		)
	)
