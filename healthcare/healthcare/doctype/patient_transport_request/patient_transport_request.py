# Copyright (c) 2025, Tacten and contributors

import frappe
from frappe import _
from frappe.model.document import Document

from healthcare.healthcare.bed_management.patient_transport import (
	cancel_transport,
	complete_transport,
	confirm_transport_arrival,
	start_transport,
)


class PatientTransportRequest(Document):
	def validate(self):
		if self.is_new():
			return
		previous = self.get_doc_before_save()
		if not previous:
			return
		if previous.status in ("Arrival Confirmed", "Cancelled") and self.status != previous.status:
			frappe.throw(_("Closed transport requests cannot be reopened."), title=_("Not Permitted"))
		if previous.status != self.status:
			frappe.throw(
				_("Status must change through Start, Complete Transport, Confirm Arrival, or Cancel."),
				title=_("Not Permitted"),
			)
		immutable = (
			"inpatient_record",
			"patient",
			"movement_context",
			"origin_service_unit",
			"destination_service_unit",
		)
		for fieldname in immutable:
			if self.get(fieldname) != previous.get(fieldname):
				frappe.throw(
					_("Field {0} cannot change after creation.").format(
						frappe.bold(self.meta.get_label(fieldname))
					),
					title=_("Not Permitted"),
				)

	@frappe.whitelist()
	def start_transport_action(self):
		start_transport(self.name)

	@frappe.whitelist()
	def complete_transport_action(self):
		complete_transport(self.name)

	@frappe.whitelist()
	def confirm_arrival_action(self):
		confirm_transport_arrival(self.name)

	@frappe.whitelist()
	def cancel_transport_action(self, cancellation_reason: str | None = None):
		cancel_transport(self.name, cancellation_reason)
