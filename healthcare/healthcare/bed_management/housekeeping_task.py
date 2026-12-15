# Copyright (c) 2025, Tacten and contributors

from __future__ import annotations

from datetime import datetime

import frappe
from frappe import _
from frappe.utils import add_to_date, get_datetime, now_datetime

from healthcare.healthcare.bed_management.post_discharge_readiness import mark_bed_ready_after_cleaning

HOUSEKEEPING_ROLE = "Housekeeping User"
HOUSEKEEPING_ADMIN_ROLES = frozenset({"Healthcare Administrator", "System Manager"})
HOUSEKEEPING_ASSIGN_ROLES = HOUSEKEEPING_ADMIN_ROLES | frozenset({"Nursing User"})

HOUSEKEEPING_ACTIVE_STATUSES = (
	"Open",
	"Assigned",
	"In Progress",
	"Pending Verification",
)

STATUS_TRANSITIONS: dict[str, frozenset[str]] = {
	"Open": frozenset({"Assigned", "Cancelled"}),
	"Assigned": frozenset({"In Progress", "Open", "Cancelled"}),
	"In Progress": frozenset({"Pending Verification", "Cancelled"}),
	"Pending Verification": frozenset({"Completed", "In Progress", "Cancelled"}),
	"Completed": frozenset(),
	"Cancelled": frozenset(),
}


def housekeeping_due_hours() -> float:
	return float(frappe.db.get_single_value("Healthcare Settings", "bed_housekeeping_due_hours") or 4)


def task_due_by(requested_on) -> datetime:
	return add_to_date(get_datetime(requested_on), hours=housekeeping_due_hours())


def refresh_task_overdue(task) -> None:
	if task.status in ("Completed", "Cancelled") or not task.due_by:
		task.is_overdue = 0
		return
	task.is_overdue = 1 if get_datetime(task.due_by) < now_datetime() else 0


def _assert_whitelisted_name(value: object, *, label: str) -> str:
	if not isinstance(value, str) or not value.strip():
		frappe.throw(_(label))
	return value.strip()


def assert_housekeeping_transition(previous_status: str | None, new_status: str) -> None:
	if not previous_status or previous_status == new_status:
		return
	allowed = STATUS_TRANSITIONS.get(previous_status, frozenset())
	if new_status not in allowed:
		frappe.throw(
			_("Housekeeping task cannot move from {0} to {1}.").format(
				frappe.bold(previous_status), frappe.bold(new_status)
			),
			title=_("Invalid Status"),
		)


def user_may_assign_housekeeping_task(task) -> bool:
	if set(frappe.get_roles()).intersection(HOUSEKEEPING_ASSIGN_ROLES):
		return True
	return HOUSEKEEPING_ROLE in frappe.get_roles() and task.status == "Open" and not task.assigned_to


def user_may_verify_housekeeping_task() -> bool:
	return bool(set(frappe.get_roles()).intersection(HOUSEKEEPING_ASSIGN_ROLES))


def assert_user_may_work_task(task) -> None:
	if set(frappe.get_roles()).intersection(HOUSEKEEPING_ADMIN_ROLES):
		return
	if HOUSEKEEPING_ROLE not in frappe.get_roles():
		frappe.throw(_("Not permitted to update this housekeeping task."), frappe.PermissionError)
	if task.assigned_to and task.assigned_to != frappe.session.user:
		frappe.throw(_("This task is assigned to another user."), frappe.PermissionError)


def _save_lifecycle_task(task) -> None:
	task.flags.via_housekeeping_lifecycle = True
	task.save()


def assert_may_refresh_housekeeping_overdue_queue() -> None:
	roles = set(frappe.get_roles())
	if roles.intersection(HOUSEKEEPING_ADMIN_ROLES | HOUSEKEEPING_ASSIGN_ROLES | {HOUSEKEEPING_ROLE}):
		return
	frappe.throw(_("You cannot refresh the housekeeping task queue."), frappe.PermissionError)


def refresh_overdue_housekeeping_tasks() -> int:
	"""Keep overdue flags current for active housekeeping work (scheduler-safe)."""
	now = now_datetime()
	active = list(HOUSEKEEPING_ACTIVE_STATUSES)
	for name in frappe.get_all(
		"Bed Housekeeping Task",
		filters={"status": ["in", ["Completed", "Cancelled"]], "is_overdue": 1},
		pluck="name",
	):
		frappe.db.set_value("Bed Housekeeping Task", name, "is_overdue", 0, update_modified=False)

	overdue_names = frappe.get_all(
		"Bed Housekeeping Task",
		filters={
			"status": ["in", active],
			"due_by": ["<", now],
			"is_overdue": 0,
		},
		pluck="name",
	)
	for name in overdue_names:
		frappe.db.set_value("Bed Housekeeping Task", name, "is_overdue", 1, update_modified=False)

	cleared = frappe.get_all(
		"Bed Housekeeping Task",
		filters={
			"status": ["in", active],
			"due_by": [">=", now],
			"is_overdue": 1,
		},
		pluck="name",
	)
	for name in cleared:
		frappe.db.set_value("Bed Housekeeping Task", name, "is_overdue", 0, update_modified=False)

	return len(overdue_names)


@frappe.whitelist()
def refresh_housekeeping_overdue_for_desk() -> int:
	assert_may_refresh_housekeeping_overdue_queue()
	return refresh_overdue_housekeeping_tasks()


@frappe.whitelist()
def assign_housekeeping_task(name: str, assigned_to: str | None = None) -> str:
	name = _assert_whitelisted_name(name, label=_("Invalid housekeeping task."))
	task = frappe.get_doc("Bed Housekeeping Task", name)
	frappe.has_permission("Bed Housekeeping Task", "write", task, throw=True)
	if not user_may_assign_housekeeping_task(task):
		frappe.throw(_("You cannot assign housekeeping tasks."), frappe.PermissionError)

	assignee = assigned_to or frappe.session.user
	if not frappe.db.exists("User", assignee):
		frappe.throw(_("User {0} does not exist.").format(frappe.bold(assignee)))

	task.assigned_to = assignee
	task.assigned_on = now_datetime()
	if task.status == "Open":
		task.status = "Assigned"
	_save_lifecycle_task(task)
	return task.name


@frappe.whitelist()
def start_housekeeping_cleaning(name: str) -> str:
	name = _assert_whitelisted_name(name, label=_("Invalid housekeeping task."))
	task = frappe.get_doc("Bed Housekeeping Task", name)
	frappe.has_permission("Bed Housekeeping Task", "write", task, throw=True)
	assert_user_may_work_task(task)
	assert_housekeeping_transition(task.status, "In Progress")

	task.status = "In Progress"
	if not task.cleaning_started_on:
		task.cleaning_started_on = now_datetime()
	_save_lifecycle_task(task)
	return task.name


@frappe.whitelist()
def complete_housekeeping_cleaning(name: str, exception_remarks: str | None = None) -> str:
	name = _assert_whitelisted_name(name, label=_("Invalid housekeeping task."))
	task = frappe.get_doc("Bed Housekeeping Task", name)
	frappe.has_permission("Bed Housekeeping Task", "write", task, throw=True)
	assert_user_may_work_task(task)
	assert_housekeeping_transition(task.status, "Pending Verification")

	task.status = "Pending Verification"
	task.cleaning_ended_on = now_datetime()
	if exception_remarks:
		task.exception_remarks = exception_remarks
	_save_lifecycle_task(task)
	return task.name


@frappe.whitelist()
def verify_housekeeping_task(name: str) -> str:
	name = _assert_whitelisted_name(name, label=_("Invalid housekeeping task."))
	task = frappe.get_doc("Bed Housekeeping Task", name)
	frappe.has_permission("Bed Housekeeping Task", "write", task, throw=True)
	if not user_may_verify_housekeeping_task():
		frappe.throw(_("You cannot verify housekeeping tasks."), frappe.PermissionError)
	assert_housekeeping_transition(task.status, "Completed")

	previous_active = _other_active_task_on_bed(task.service_unit, exclude=task.name)
	task.status = "Completed"
	verified = now_datetime()
	task.verified_on = verified
	task.verified_by = frappe.session.user
	task.completed_on = verified
	_save_lifecycle_task(task)

	if not previous_active:
		mark_bed_ready_after_cleaning(task.service_unit)
	return task.name


@frappe.whitelist()
def request_housekeeping_reclean(name: str, exception_remarks: str) -> str:
	name = _assert_whitelisted_name(name, label=_("Invalid housekeeping task."))
	if not exception_remarks:
		frappe.throw(_("Remarks are required for a re-clean request."), title=_("Remarks Required"))

	task = frappe.get_doc("Bed Housekeeping Task", name)
	frappe.has_permission("Bed Housekeeping Task", "write", task, throw=True)
	if not user_may_verify_housekeeping_task():
		frappe.throw(_("You cannot request a re-clean."), frappe.PermissionError)
	if task.status != "Pending Verification":
		frappe.throw(_("Re-clean can only be requested while verification is pending."))

	task.status = "In Progress"
	task.is_reclean = 1
	task.exception_remarks = exception_remarks
	task.cleaning_started_on = now_datetime()
	task.cleaning_ended_on = None
	task.verified_on = None
	task.verified_by = None
	task.completed_on = None
	_save_lifecycle_task(task)
	return task.name


@frappe.whitelist()
def skip_cleaning_to_ready(service_unit: str, reason: str | None = None) -> None:
	service_unit = _assert_whitelisted_name(service_unit, label=_("Invalid bed."))
	frappe.only_for(HOUSEKEEPING_ADMIN_ROLES)
	if not frappe.db.get_single_value("Healthcare Settings", "bed_post_discharge_cleaning_required"):
		frappe.throw(_("Post-discharge cleaning is already disabled in Healthcare Settings."))

	_cancel_active_tasks(service_unit, reason=reason or _("Cleaning skipped by administrator."))
	mark_bed_ready_after_cleaning(service_unit)


def _other_active_task_on_bed(service_unit: str, *, exclude: str | None = None) -> bool:
	filters = {
		"service_unit": service_unit,
		"status": ["in", list(HOUSEKEEPING_ACTIVE_STATUSES)],
	}
	if exclude:
		filters["name"] = ["!=", exclude]
	return bool(frappe.db.exists("Bed Housekeeping Task", filters))


def force_verify_housekeeping_task(name: str, *, user: str | None = None) -> None:
	"""Administrator path that closes a task without stepping through the UI lifecycle."""
	task = frappe.get_doc("Bed Housekeeping Task", name)
	verified = now_datetime()
	user = user or frappe.session.user
	frappe.db.set_value(
		"Bed Housekeeping Task",
		name,
		{
			"status": "Completed",
			"verified_on": verified,
			"verified_by": user,
			"completed_on": verified,
			"cleaning_ended_on": task.cleaning_ended_on or verified,
			"cleaning_started_on": task.cleaning_started_on or task.requested_on or verified,
			"is_overdue": 0,
		},
		update_modified=True,
	)


def _cancel_active_tasks(service_unit: str, *, reason: str | None = None) -> None:
	for name in frappe.get_all(
		"Bed Housekeeping Task",
		filters={"service_unit": service_unit, "status": ["in", list(HOUSEKEEPING_ACTIVE_STATUSES)]},
		pluck="name",
	):
		task = frappe.get_doc("Bed Housekeeping Task", name)
		task.status = "Cancelled"
		if reason:
			task.exception_remarks = reason
		task.flags.via_housekeeping_lifecycle = True
		task.save(ignore_permissions=True)
