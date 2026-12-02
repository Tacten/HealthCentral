# Copyright (c) 2026, healthcare and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class SampleRejectionReason(Document):
	def before_naming(self):
		# The name is derived from reason_code before validate() runs, so normalise here too.
		self.reason_code = self.get_normalized_reason_code()

	def validate(self):
		self.reason_code = self.get_normalized_reason_code()

	def get_normalized_reason_code(self) -> str:
		reason_code = (self.reason_code or "").strip().upper()
		if not reason_code:
			frappe.throw(_("Reason Code cannot be empty or whitespace only."), title=_("Invalid Reason Code"))
		return reason_code
