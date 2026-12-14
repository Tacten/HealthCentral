# Copyright (c) 2025, Tacten and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime

from healthcare.healthcare.bed_management.housekeeping_task import (
	assert_housekeeping_transition,
	refresh_task_overdue,
	task_due_by,
)


class BedHousekeepingTask(Document):
	def validate(self):
		previous = self.get_doc_before_save()
		if previous and previous.status == "Completed" and self.status != "Completed":
			frappe.throw(
				_("Completed housekeeping tasks cannot be reopened."),
				title=_("Task Completed"),
			)

		if (
			previous
			and self.status != previous.status
			and not getattr(self.flags, "via_housekeeping_lifecycle", False)
		):
			frappe.throw(
				_("Change housekeeping status using the action buttons."),
				title=_("Use Housekeeping Actions"),
			)

		assert_housekeeping_transition(previous.status if previous else None, self.status)

		if not self.requested_on:
			self.requested_on = now_datetime()
		if not self.due_by and self.requested_on:
			self.due_by = task_due_by(self.requested_on)

		if self.status == "Completed":
			if not self.completed_on:
				self.completed_on = self.verified_on or now_datetime()
			if not self.verified_on:
				self.verified_on = self.completed_on
			if not self.verified_by:
				self.verified_by = frappe.session.user

		refresh_task_overdue(self)
