# Copyright (c) 2025, Tacten and contributors
# For license information, please see license.txt

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import get_datetime, now_datetime

from healthcare.healthcare.bed_management.operational_readiness import (
	MAINTENANCE,
	READY,
	VACANT,
	VACANT_READY,
	assert_bed_unoccupied_for_operational_hold,
	validate_transition,
)

MAINTENANCE_USER_ROLE = "Maintenance User"
MAINTENANCE_ADMIN_ROLES = frozenset({"Healthcare Administrator", "System Manager"})
MAINTENANCE_ASSIGN_ROLES = MAINTENANCE_ADMIN_ROLES | frozenset({"Nursing User"})
MAINTENANCE_WORK_ROLES = MAINTENANCE_ADMIN_ROLES | frozenset({MAINTENANCE_USER_ROLE})

MAINTENANCE_ACTIVE_STATUSES = (
	"Open",
	"In Progress",
	"Pending Return to Service",
)

STATUS_TRANSITIONS: dict[str, frozenset[str]] = {
	"Open": frozenset({"In Progress", "Cancelled"}),
	"In Progress": frozenset({"Pending Return to Service", "Cancelled"}),
	"Pending Return to Service": frozenset({"Completed", "In Progress", "Cancelled"}),
	"Completed": frozenset(),
	"Cancelled": frozenset(),
}


def maintenance_release_target() -> str:
	if frappe.db.get_single_value("Healthcare Settings", "bed_restrict_allocatable_to_vacant"):
		return VACANT
	return READY


def assert_maintenance_transition(previous_status: str | None, new_status: str) -> None:
	if not previous_status or previous_status == new_status:
		return
	allowed = STATUS_TRANSITIONS.get(previous_status, frozenset())
	if new_status not in allowed:
		frappe.throw(
			_("Maintenance task cannot move from {0} to {1}.").format(
				frappe.bold(previous_status), frappe.bold(new_status)
			),
			title=_("Invalid Status"),
		)


def user_may_start_bed_maintenance() -> bool:
	return bool(set(frappe.get_roles()).intersection(MAINTENANCE_WORK_ROLES))


def assert_user_may_start_bed_maintenance() -> None:
	if user_may_start_bed_maintenance():
		return
	frappe.throw(_("You cannot start bed maintenance."), frappe.PermissionError)


def assert_may_access_bed_for_maintenance_start(service_unit: str) -> None:
	roles = set(frappe.get_roles())
	if roles.intersection(MAINTENANCE_ADMIN_ROLES):
		frappe.has_permission("Healthcare Service Unit", "write", service_unit, throw=True)
		return
	if MAINTENANCE_USER_ROLE in roles and not roles.intersection(MAINTENANCE_ASSIGN_ROLES):
		lock_inpatient_bed_for_maintenance(service_unit)
		return
	if roles.intersection(MAINTENANCE_ASSIGN_ROLES):
		frappe.has_permission("Healthcare Service Unit", "read", service_unit, throw=True)
		return
	frappe.throw(_("You do not have access to this bed."), frappe.PermissionError)


def user_may_assign_maintenance_task(task) -> bool:
	if set(frappe.get_roles()).intersection(MAINTENANCE_ASSIGN_ROLES):
		return True
	return MAINTENANCE_USER_ROLE in frappe.get_roles() and task.status == "Open" and not task.assigned_to


def user_may_confirm_return_to_service() -> bool:
	return bool(set(frappe.get_roles()).intersection(MAINTENANCE_ASSIGN_ROLES))


def assert_user_may_work_maintenance_task(task) -> None:
	if set(frappe.get_roles()).intersection(MAINTENANCE_ADMIN_ROLES):
		return
	if MAINTENANCE_USER_ROLE not in frappe.get_roles():
		frappe.throw(_("Not permitted to update this maintenance task."), frappe.PermissionError)
	if task.assigned_to and task.assigned_to != frappe.session.user:
		frappe.throw(_("This maintenance task is assigned to another user."), frappe.PermissionError)


def _save_lifecycle_task(task) -> None:
	task.flags.via_maintenance_lifecycle = True
	task.save()


def bed_has_active_maintenance_task(service_unit: str) -> bool:
	if not frappe.db.table_exists("Bed Maintenance Task"):
		return False
	return bool(
		frappe.db.exists(
			"Bed Maintenance Task",
			{"service_unit": service_unit, "status": ["in", list(MAINTENANCE_ACTIVE_STATUSES)]},
		)
	)


def mark_bed_returned_after_maintenance(service_unit: str, *, reason: str | None = None) -> None:
	from_state = (
		frappe.db.get_value("Healthcare Service Unit", service_unit, "operational_readiness") or VACANT
	)
	if from_state != MAINTENANCE:
		return

	to_state = maintenance_release_target()
	validate_transition(from_state, to_state)
	doc = frappe.get_doc("Healthcare Service Unit", service_unit)
	doc.operational_readiness = to_state
	doc.flags.via_operational_readiness_transition = True
	doc.flags.transition_reason = reason or _("Bed maintenance return to service confirmed.")
	doc.save(ignore_permissions=True)


def _assert_whitelisted_name(value: object, *, label: str) -> str:
	if not isinstance(value, str) or not value.strip():
		frappe.throw(_(label))
	return value.strip()


def lock_inpatient_bed_for_maintenance(service_unit: str) -> None:
	name = _assert_whitelisted_name(service_unit, label=_("Invalid bed."))
	bed = frappe.db.get_value(
		"Healthcare Service Unit", name, ["name", "inpatient_occupancy"], as_dict=True, for_update=True
	)
	if not bed or not bed.inpatient_occupancy:
		frappe.throw(
			_("Service Unit {0} is not an inpatient bed.").format(frappe.bold(name)),
			title=_("Invalid Bed"),
		)


def _load_maintenance_task_for_update(name: str):
	frappe.db.get_value("Bed Maintenance Task", name, "name", for_update=True)
	return frappe.get_doc("Bed Maintenance Task", name)


def user_may_pick_maintenance_assignee() -> bool:
	return bool(set(frappe.get_roles()).intersection(MAINTENANCE_ASSIGN_ROLES))


def assert_maintenance_assignee(assignee: str) -> None:
	if not isinstance(assignee, str) or not assignee.strip():
		frappe.throw(_("Invalid assignee."))
	assignee = assignee.strip()
	if not frappe.db.exists("User", assignee):
		frappe.throw(_("User {0} does not exist.").format(frappe.bold(assignee)))
	if not frappe.db.get_value("User", assignee, "enabled"):
		frappe.throw(_("User {0} is disabled.").format(frappe.bold(assignee)))
	if MAINTENANCE_USER_ROLE not in frappe.get_roles(assignee):
		frappe.throw(
			_("Assign maintenance tasks only to users with the {0} role.").format(
				frappe.bold(MAINTENANCE_USER_ROLE)
			),
			title=_("Invalid Assignee"),
		)


@frappe.whitelist()
def start_bed_maintenance(service_unit: str, reason: str, expected_end_on: str | None = None) -> str:
	service_unit = _assert_whitelisted_name(service_unit, label=_("Invalid bed."))
	assert_user_may_start_bed_maintenance()
	assert_may_access_bed_for_maintenance_start(service_unit)

	reason = (reason or "").strip()
	if not reason:
		frappe.throw(_("A reason is required to start maintenance."), title=_("Reason Required"))

	lock_inpatient_bed_for_maintenance(service_unit)
	if bed_has_active_maintenance_task(service_unit):
		frappe.throw(
			_("This bed already has an active maintenance task."), title=_("Maintenance In Progress")
		)

	doc = frappe.get_doc("Healthcare Service Unit", service_unit)
	if not doc.inpatient_occupancy:
		frappe.throw(_("Operational readiness applies only to inpatient beds."))

	from_state = doc.operational_readiness or VACANT
	if from_state not in VACANT_READY:
		frappe.throw(
			_("Maintenance can only start from Vacant or Ready for allocation."),
			title=_("Invalid Maintenance Start"),
		)

	assert_bed_unoccupied_for_operational_hold(service_unit)

	started_on = now_datetime()
	task = frappe.get_doc(
		{
			"doctype": "Bed Maintenance Task",
			"service_unit": service_unit,
			"status": "Open",
			"reason": reason,
			"maintenance_started_on": started_on,
			"expected_end_on": get_datetime(expected_end_on) if expected_end_on else None,
		}
	)
	task.flags.via_maintenance_lifecycle = True
	task.insert(ignore_permissions=True)

	from healthcare.healthcare.bed_management.bed_block import _apply_operational_transition

	_apply_operational_transition(service_unit, MAINTENANCE, reason, check_permission=False)
	return task.name


@frappe.whitelist()
def begin_maintenance_work(name: str) -> str:
	name = _assert_whitelisted_name(name, label=_("Invalid maintenance task."))
	task = _load_maintenance_task_for_update(name)
	frappe.has_permission("Bed Maintenance Task", "write", task, throw=True)
	assert_user_may_work_maintenance_task(task)
	assert_maintenance_transition(task.status, "In Progress")

	if task.status == "Open" and not task.assigned_to:
		task.assigned_to = frappe.session.user
		task.assigned_on = now_datetime()
	task.status = "In Progress"
	_save_lifecycle_task(task)
	return task.name


@frappe.whitelist()
def complete_maintenance_work(name: str) -> str:
	name = _assert_whitelisted_name(name, label=_("Invalid maintenance task."))
	task = _load_maintenance_task_for_update(name)
	frappe.has_permission("Bed Maintenance Task", "write", task, throw=True)
	assert_user_may_work_maintenance_task(task)
	assert_maintenance_transition(task.status, "Pending Return to Service")

	task.status = "Pending Return to Service"
	task.maintenance_completed_on = now_datetime()
	_save_lifecycle_task(task)
	return task.name


@frappe.whitelist()
def confirm_return_to_service(name: str) -> str:
	name = _assert_whitelisted_name(name, label=_("Invalid maintenance task."))
	task = _load_maintenance_task_for_update(name)
	if task.status != "Pending Return to Service":
		frappe.throw(_("Return to service can only be confirmed after maintenance work is completed."))
	frappe.has_permission("Bed Maintenance Task", "write", task, throw=True)
	if not user_may_confirm_return_to_service():
		frappe.throw(_("You cannot confirm return to service."), frappe.PermissionError)
	assert_maintenance_transition(task.status, "Completed")

	lock_inpatient_bed_for_maintenance(task.service_unit)

	other_active = frappe.db.exists(
		"Bed Maintenance Task",
		{
			"service_unit": task.service_unit,
			"status": ["in", list(MAINTENANCE_ACTIVE_STATUSES)],
			"name": ["!=", task.name],
		},
	)

	confirmed = now_datetime()
	task.status = "Completed"
	task.return_to_service_on = confirmed
	task.return_to_service_by = frappe.session.user
	task.completed_on = confirmed
	_save_lifecycle_task(task)

	if not other_active:
		mark_bed_returned_after_maintenance(task.service_unit)
	return task.name


@frappe.whitelist()
def assign_maintenance_task(name: str, assigned_to: str | None = None) -> str:
	name = _assert_whitelisted_name(name, label=_("Invalid maintenance task."))
	task = _load_maintenance_task_for_update(name)
	frappe.has_permission("Bed Maintenance Task", "write", task, throw=True)
	if not user_may_assign_maintenance_task(task):
		frappe.throw(_("You cannot assign maintenance tasks."), frappe.PermissionError)

	lock_inpatient_bed_for_maintenance(task.service_unit)

	if assigned_to is not None and not isinstance(assigned_to, str):
		frappe.throw(_("Invalid assignee."))

	if user_may_pick_maintenance_assignee():
		assignee = (assigned_to or frappe.session.user).strip()
		assert_maintenance_assignee(assignee)
	elif task.status != "Open" or task.assigned_to:
		frappe.throw(_("You can only assign open unassigned tasks to yourself."), frappe.PermissionError)
	else:
		if assigned_to and assigned_to.strip() != frappe.session.user:
			frappe.throw(_("You can only assign this task to yourself."), frappe.PermissionError)
		assignee = frappe.session.user
		assert_maintenance_assignee(assignee)

	if task.assigned_to and task.assigned_to != assignee and not user_may_pick_maintenance_assignee():
		frappe.throw(_("This task is already assigned to another user."), frappe.ValidationError)

	task.assigned_to = assignee
	task.assigned_on = now_datetime()
	_save_lifecycle_task(task)
	return task.name
