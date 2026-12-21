# Copyright (c) 2025, Tacten and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime


class BedOperationalStatusHistory(Document):
	def validate(self):
		if self.is_new():
			self._ensure_valid_changed_by()
		else:
			frappe.throw(_("Operational status history cannot be modified."), title=_("Not Permitted"))

	def before_insert(self):
		self._ensure_valid_changed_by()
		if not self.changed_on:
			self.changed_on = now_datetime()

	def _ensure_valid_changed_by(self) -> None:
		from healthcare.healthcare.bed_management.operational_readiness import bed_change_actor

		user = self.changed_by or self.owner
		if not user or not frappe.db.exists("User", user):
			user = bed_change_actor()
		self.changed_by = user
