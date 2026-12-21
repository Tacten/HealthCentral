# Copyright (c) 2025, Tacten and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class InpatientTransferHistory(Document):
	def validate(self):
		if not self.is_new():
			frappe.throw(_("Transfer history cannot be modified."), title=_("Not Permitted"))
