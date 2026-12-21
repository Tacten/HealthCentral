# Copyright (c) 2025, Tacten and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime


class BedReservationAudit(Document):
	def validate(self):
		if not self.is_new():
			frappe.throw(_("Reservation audit entries cannot be modified."), title=_("Not Permitted"))

	def before_insert(self):
		user = self.performed_by or frappe.session.user
		if not user or not frappe.db.exists("User", user):
			user = "Administrator"
		self.performed_by = user
		if not self.performed_on:
			self.performed_on = now_datetime()
