# Copyright (c) 2025, Tacten and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime


class BedHousekeepingTask(Document):
	def validate(self):
		if self.status == "Completed" and not self.completed_on:
			self.completed_on = now_datetime()

		previous = self.get_doc_before_save()
		if previous and previous.status == "Completed" and self.status != "Completed":
			frappe.throw(
				_("Completed housekeeping tasks cannot be reopened."),
				title=_("Task Completed"),
			)

	def on_update(self):
		if self.status != "Completed" or not self.has_value_changed("status"):
			return

		open_task = frappe.db.get_value(
			"Bed Housekeeping Task",
			{
				"service_unit": self.service_unit,
				"status": "Open",
				"task_type": "Post-Discharge Cleaning",
			},
			"name",
		)
		if open_task and open_task != self.name:
			return

		from healthcare.healthcare.bed_management.post_discharge_readiness import (
			mark_bed_ready_after_cleaning,
		)

		mark_bed_ready_after_cleaning(self.service_unit)
