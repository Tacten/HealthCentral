# Copyright (c) 2025, Tacten and contributors
# For license information, please see license.txt

from frappe.model.document import Document
from frappe.utils import now_datetime


class BedHousekeepingTask(Document):
	def validate(self):
		if self.status == "Completed" and not self.completed_on:
			self.completed_on = now_datetime()

	def on_update(self):
		if self.status != "Completed" or not self.has_value_changed("status"):
			return

		from healthcare.healthcare.bed_management.post_discharge_readiness import (
			mark_bed_ready_after_cleaning,
		)

		mark_bed_ready_after_cleaning(self.service_unit)
