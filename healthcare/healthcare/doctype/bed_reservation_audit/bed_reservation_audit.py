# Copyright (c) 2025, Tacten and contributors

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime


class BedReservationAudit(Document):
	def validate(self):
		if not self.is_new():
			frappe.throw(_("Reservation audit entries cannot be modified."), title=_("Not Permitted"))

	def before_insert(self):
		if not self.performed_by:
			self.performed_by = frappe.session.user
		if not self.performed_on:
			self.performed_on = now_datetime()
