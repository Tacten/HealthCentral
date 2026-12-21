# Copyright (c) 2025, Tacten and contributors
# For license information, please see license.txt

from __future__ import annotations

from datetime import datetime

import frappe
from frappe import _
from frappe.utils import add_to_date, get_datetime, now_datetime

from healthcare.healthcare.bed_management.operational_readiness import CLEANING
from healthcare.healthcare.bed_management.post_discharge_readiness import (
	create_bed_housekeeping_task,
	mark_bed_ready_after_cleaning,
)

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


def lock_inpatient_bed_for_housekeeping(service_unit: str) -> None:
	"""Serialize housekeeping create, assign, and verify for one bed."""
	name = _assert_whitelisted_name(service_unit, label=_("Invalid bed."))
	bed = frappe.db.get_value(
		"Healthcare Service Unit", name, ["name", "inpatient_occupancy"], as_dict=True, for_update=True
	)
	if not bed or not bed.inpatient_occupancy:
		frappe.throw(
			_("Service Unit {0} is not an inpatient bed.").format(frappe.bold(name)),
			title=_("Invalid Bed"),
		)


def _load_housekeeping_task_for_update(name: str):
	frappe.db.get_value("Bed Housekeeping Task", name, "name", for_update=True)
	return frappe.get_doc("Bed Housekeeping Task", name)


def _lock_bed_then_housekeeping_task(name: str):
	"""Lock the inpatient bed before its housekeeping task (consistent global order)."""
	service_unit = frappe.db.get_value("Bed Housekeeping Task", name, "service_unit")
	if not service_unit:
		frappe.throw(_("Housekeeping task {0} was not found.").format(frappe.bold(name)))
	lock_inpatient_bed_for_housekeeping(service_unit)
	return _load_housekeeping_task_for_update(name)


def user_may_pick_housekeeping_assignee() -> bool:
	return bool(set(frappe.get_roles()).intersection(HOUSEKEEPING_ASSIGN_ROLES))


def user_may_skip_cleaning_to_ready() -> bool:
	return bool(set(frappe.get_roles()).intersection(HOUSEKEEPING_ADMIN_ROLES))


def assert_housekeeping_assignee(assignee: str) -> None:
	if not isinstance(assignee, str) or not assignee.strip():
		frappe.throw(_("Invalid assignee."))
	assignee = assignee.strip()
	if not frappe.db.exists("User", assignee):
		frappe.throw(_("User {0} does not exist.").format(frappe.bold(assignee)))
	if not frappe.db.get_value("User", assignee, "enabled"):
		frappe.throw(_("User {0} is disabled.").format(frappe.bold(assignee)))
	if HOUSEKEEPING_ROLE not in frappe.get_roles(assignee):
		frappe.throw(
			_("Assign housekeeping tasks only to users with the {0} role.").format(
				frappe.bold(HOUSEKEEPING_ROLE)
			),
			title=_("Invalid Assignee"),
		)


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

	task = _lock_bed_then_housekeeping_task(name)

	if assigned_to is not None and not isinstance(assigned_to, str):
		frappe.throw(_("Invalid assignee."))

	if user_may_pick_housekeeping_assignee():
		assignee = (assigned_to or frappe.session.user).strip()
		assert_housekeeping_assignee(assignee)
	elif task.status != "Open" or task.assigned_to:
		frappe.throw(_("You can only assign open unassigned tasks to yourself."), frappe.PermissionError)
	else:
		if assigned_to and assigned_to.strip() != frappe.session.user:
			frappe.throw(_("You can only assign this task to yourself."), frappe.PermissionError)
		assignee = frappe.session.user
		assert_housekeeping_assignee(assignee)

	if task.assigned_to and task.assigned_to != assignee:
		if not user_may_pick_housekeeping_assignee():
			frappe.throw(_("This task is already assigned to another user."), frappe.ValidationError)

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
	task = _lock_bed_then_housekeeping_task(name)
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
	task = _lock_bed_then_housekeeping_task(name)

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

	task = _lock_bed_then_housekeeping_task(name)
	assert_housekeeping_transition(task.status, "Completed")

	task.status = "Completed"
	verified = now_datetime()
	task.verified_on = verified
	task.verified_by = frappe.session.user
	task.completed_on = verified
	_save_lifecycle_task(task)

	if not _other_active_task_on_bed(task.service_unit):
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

	task = _lock_bed_then_housekeeping_task(name)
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
def cancel_housekeeping_task(name: str, reason: str | None = None) -> str:
	name = _assert_whitelisted_name(name, label=_("Invalid housekeeping task."))
	if not user_may_pick_housekeeping_assignee():
		frappe.throw(_("You cannot cancel housekeeping tasks."), frappe.PermissionError)

	task = frappe.get_doc("Bed Housekeeping Task", name)
	frappe.has_permission("Bed Housekeeping Task", "write", task, throw=True)
	task = _lock_bed_then_housekeeping_task(name)
	assert_housekeeping_transition(task.status, "Cancelled")

	task.status = "Cancelled"
	if reason:
		task.exception_remarks = reason
	_save_lifecycle_task(task)
	return task.name


@frappe.whitelist()
def amend_cancelled_housekeeping_task(name: str, reason: str | None = None) -> str:
	"""Create a replacement open task when a cancelled task should resume cleaning on the same bed."""
	name = _assert_whitelisted_name(name, label=_("Invalid housekeeping task."))
	reason = (reason or "").strip()
	if not reason:
		frappe.throw(_("A reason is required to amend a cancelled task."), title=_("Reason Required"))
	if not user_may_pick_housekeeping_assignee():
		frappe.throw(_("You cannot amend housekeeping tasks."), frappe.PermissionError)

	cancelled = frappe.get_doc("Bed Housekeeping Task", name)
	frappe.has_permission("Bed Housekeeping Task", "write", cancelled, throw=True)
	if cancelled.status != "Cancelled":
		frappe.throw(_("Only cancelled tasks can be amended."), title=_("Not Cancelled"))
	if cancelled.task_type != "Post-Discharge Cleaning":
		frappe.throw(_("Only post-discharge cleaning tasks can be amended."), title=_("Invalid Task Type"))

	cancelled = _lock_bed_then_housekeeping_task(name)
	if cancelled.status != "Cancelled":
		frappe.throw(_("Only cancelled tasks can be amended."), title=_("Not Cancelled"))
	operational_state = frappe.db.get_value(
		"Healthcare Service Unit", cancelled.service_unit, "operational_readiness"
	)
	if operational_state != CLEANING:
		frappe.throw(
			_("Bed {0} must be in Cleaning before a replacement housekeeping task can be created.").format(
				frappe.bold(cancelled.service_unit)
			),
			title=_("Bed Not Cleaning"),
		)
	if _other_active_task_on_bed(cancelled.service_unit):
		frappe.throw(
			_("Bed {0} already has an active housekeeping task.").format(frappe.bold(cancelled.service_unit)),
			title=_("Active Task Exists"),
		)

	new_name = create_bed_housekeeping_task(
		cancelled.service_unit,
		inpatient_record=cancelled.inpatient_record,
	)
	if not new_name:
		frappe.throw(
			_("Could not create a replacement task for bed {0}.").format(frappe.bold(cancelled.service_unit)),
			title=_("Create Failed"),
		)

	frappe.db.set_value(
		"Bed Housekeeping Task",
		new_name,
		{
			"amended_from": cancelled.name,
			"exception_remarks": _("Amended from {0}: {1}").format(cancelled.name, reason),
		},
		update_modified=True,
	)
	return new_name


@frappe.whitelist()
def skip_cleaning_to_ready(service_unit: str, reason: str | None = None) -> None:
	service_unit = _assert_whitelisted_name(service_unit, label=_("Invalid bed."))
	if not user_may_skip_cleaning_to_ready():
		frappe.throw(_("You cannot skip post-discharge cleaning."), frappe.PermissionError)
	if not frappe.db.get_single_value("Healthcare Settings", "bed_post_discharge_cleaning_required"):
		frappe.throw(_("Post-discharge cleaning is already disabled in Healthcare Settings."))

	lock_inpatient_bed_for_housekeeping(service_unit)
	active_names = frappe.get_all(
		"Bed Housekeeping Task",
		filters={"service_unit": service_unit, "status": ["in", list(HOUSEKEEPING_ACTIVE_STATUSES)]},
		pluck="name",
	)
	for name in active_names:
		_load_housekeeping_task_for_update(name)
	_cancel_active_tasks(
		service_unit,
		reason=reason or _("Cleaning skipped by administrator."),
		task_names=active_names,
	)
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
	service_unit = frappe.db.get_value("Bed Housekeeping Task", name, "service_unit")
	if service_unit:
		lock_inpatient_bed_for_housekeeping(service_unit)
	_load_housekeeping_task_for_update(name)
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


def _cancel_active_tasks(
	service_unit: str,
	*,
	reason: str | None = None,
	task_names: list[str] | None = None,
) -> None:
	if task_names is None:
		task_names = frappe.get_all(
			"Bed Housekeeping Task",
			filters={"service_unit": service_unit, "status": ["in", list(HOUSEKEEPING_ACTIVE_STATUSES)]},
			pluck="name",
		)
	for name in task_names:
		_load_housekeeping_task_for_update(name)
		task = frappe.get_doc("Bed Housekeeping Task", name)
		task.status = "Cancelled"
		if reason:
			task.exception_remarks = reason
		task.flags.via_housekeeping_lifecycle = True
		task.save(ignore_permissions=True)
