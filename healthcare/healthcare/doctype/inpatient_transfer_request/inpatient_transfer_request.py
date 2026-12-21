# Copyright (c) 2025, Tacten and contributors
# For license information, please see license.txt

from __future__ import annotations

import frappe
from frappe import _
from frappe.model.document import Document

from healthcare.healthcare.bed_management.transfer_approval import (
	approve_transfer_request,
	cancel_transfer_request,
	confirm_transfer_arrival,
	reject_transfer_request,
)


class InpatientTransferRequest(Document):
	def validate(self):
		if self.is_new():
			return
		previous = self.get_doc_before_save()
		if not previous:
			return
		if previous.status in ("Completed", "Rejected", "Cancelled") and self.status != previous.status:
			frappe.throw(
				_("Completed or closed transfer requests cannot be reopened."),
				title=_("Not Permitted"),
			)
		if previous.status != self.status:
			frappe.throw(
				_(
					"Transfer request status can only change through Approve, Reject, Cancel, or Confirm Arrival."
				),
				title=_("Not Permitted"),
			)
		immutable = (
			"inpatient_record",
			"patient",
			"from_service_unit",
			"to_service_unit",
			"destination_ward",
			"planned_check_in",
		)
		for fieldname in immutable:
			if self.get(fieldname) != previous.get(fieldname):
				frappe.throw(
					_("Field {0} cannot be changed after the request is created.").format(
						frappe.bold(self.meta.get_label(fieldname))
					),
					title=_("Not Permitted"),
				)

	@frappe.whitelist()
	def approve(self):
		approve_transfer_request(self.name)

	@frappe.whitelist()
	def reject(self, rejection_reason: str | None = None):
		reject_transfer_request(self.name, rejection_reason)

	@frappe.whitelist()
	def confirm_arrival(self, check_in: str | None = None):
		confirm_transfer_arrival(self.name, check_in)

	@frappe.whitelist()
	def cancel(self, cancellation_reason: str | None = None):
		cancel_transfer_request(self.name, cancellation_reason)
