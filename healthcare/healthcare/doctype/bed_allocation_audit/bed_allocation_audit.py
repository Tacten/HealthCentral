# Copyright (c) 2025, Tacten and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime


class BedAllocationAudit(Document):
	def validate(self):
		if not self.is_new():
			frappe.throw(_("Allocation audit records cannot be modified."), title=_("Not Permitted"))

	def before_insert(self):
		if not self.allocated_by:
			self.allocated_by = self.owner
		if not self.allocated_on:
			self.allocated_on = now_datetime()
