# Copyright (c) 2025, Tacten and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime


class BedAttributeHistory(Document):
	def validate(self):
		if not self.is_new():
			frappe.throw(_("Bed attribute history cannot be modified."), title=_("Not Permitted"))

	def before_insert(self):
		if not self.changed_by:
			self.changed_by = self.owner
		if not self.changed_on:
			self.changed_on = now_datetime()
