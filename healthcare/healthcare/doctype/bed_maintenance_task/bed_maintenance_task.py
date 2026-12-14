# Copyright (c) 2025, Tacten and contributors

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime

from healthcare.healthcare.bed_management.bed_maintenance import (
	assert_maintenance_transition,
	user_may_assign_maintenance_task,
)


class BedMaintenanceTask(Document):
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
			if not getattr(self.flags, "via_maintenance_lifecycle", False):
				frappe.throw(
					_("Assign maintenance work using the action buttons."),
					title=_("Use Maintenance Actions"),
				)
			if not user_may_assign_maintenance_task(previous):
				frappe.throw(_("You cannot assign maintenance tasks."), frappe.PermissionError)

		assert_maintenance_transition(previous.status if previous else None, self.status)

		if not self.maintenance_started_on:
			self.maintenance_started_on = now_datetime()

		if self.status == "Completed" and not self.completed_on:
			self.completed_on = self.return_to_service_on or now_datetime()
