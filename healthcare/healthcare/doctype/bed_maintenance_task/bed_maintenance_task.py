# Copyright (c) 2025, Tacten and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime

from healthcare.healthcare.bed_management.bed_maintenance import (
	MAINTENANCE_ACTIVE_STATUSES,
	MAINTENANCE_ASSIGN_ROLES,
	assert_maintenance_assignee,
	assert_maintenance_transition,
	user_may_assign_maintenance_task,
)


class BedMaintenanceTask(Document):
	def on_trash(self):
		if frappe.flags.in_import:
			return
		if self.status in MAINTENANCE_ACTIVE_STATUSES or self.status == "Completed":
			frappe.throw(
				_("Bed maintenance tasks cannot be deleted. Use maintenance actions to close work."),
				title=_("Deletion Not Allowed"),
			)

	def before_insert(self):
		if frappe.flags.in_import or getattr(self.flags, "via_maintenance_lifecycle", False):
			return
		frappe.throw(
			_("Start maintenance from the bed actions instead of creating a task directly."),
			title=_("Use Start Maintenance"),
		)

	def validate(self):
		previous = self.get_doc_before_save()
		if previous and previous.status == "Completed" and self.status != "Completed":
			frappe.throw(
				_("Completed maintenance tasks cannot be reopened."),
				title=_("Task Completed"),
			)

		if (
			previous
			and self.status != previous.status
			and not getattr(self.flags, "via_maintenance_lifecycle", False)
		):
			frappe.throw(
				_("Change maintenance status using the action buttons."),
				title=_("Use Maintenance Actions"),
			)

		if previous and previous.service_unit != self.service_unit:
			frappe.throw(
				_("The linked bed cannot be changed on a maintenance task."),
				title=_("Bed Locked"),
			)

		if previous and (previous.assigned_to or "") != (self.assigned_to or ""):
			if set(frappe.get_roles()).intersection(MAINTENANCE_ASSIGN_ROLES):
				pass
			else:
				may_assign = user_may_assign_maintenance_task(self) or user_may_assign_maintenance_task(
					previous
				)
				if not getattr(self.flags, "via_maintenance_lifecycle", False):
					if not may_assign:
						frappe.throw(
							_("Assign maintenance work using the action buttons."),
							title=_("Use Maintenance Actions"),
						)
				elif not may_assign:
					frappe.throw(_("You cannot assign maintenance tasks."), frappe.PermissionError)

		if self.assigned_to and not frappe.flags.in_import:
			assert_maintenance_assignee(self.assigned_to)
			if previous and (previous.assigned_to or "") != (self.assigned_to or ""):
				self.assigned_on = self.assigned_on or now_datetime()

		assert_maintenance_transition(previous.status if previous else None, self.status)

		if not self.maintenance_started_on:
			self.maintenance_started_on = now_datetime()

		if self.status == "Completed" and not self.completed_on:
			self.completed_on = self.return_to_service_on or now_datetime()
