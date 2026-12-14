# Copyright (c) 2025, Tacten and contributors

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
	return f"""`tabHealthcare Service Unit`.name IN (
		SELECT service_unit
		FROM `tabBed Housekeeping Task`
		WHERE assigned_to = {frappe.db.escape(user)}
			AND status IN ({active})
	)"""
