# Copyright (c) 2025, Tacten and contributors

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime

from healthcare.healthcare.bed_management.patient_transport import (
	assert_no_open_transport_for_inpatient,
	assert_origin_destination_differ,
	cancel_transport,
	complete_transport,
	confirm_transport_arrival,
	has_transport_permission,
	is_transport_lifecycle_save,
	start_transport,
)
from healthcare.healthcare.bed_management.ward_scope import assert_transport_scope


class PatientTransportRequest(Document):
	def validate(self):
		if self.is_new():
			frappe.has_permission("Inpatient Record", "write", self.inpatient_record, throw=True)
			assert_transport_scope(self.origin_service_unit, self.destination_service_unit)
			assert_origin_destination_differ(self.origin_service_unit, self.destination_service_unit)
			assert_no_open_transport_for_inpatient(self.inpatient_record)
			if not has_transport_permission(self, ptype="create"):
				frappe.throw(_("You cannot create this transport request."), frappe.PermissionError)
			if not self.requested_by:
				self.requested_by = frappe.session.user
			if not self.requested_on:
				self.requested_on = now_datetime()
			return
		previous = self.get_doc_before_save()
		if not previous:
			return
		if previous.status in ("Arrival Confirmed", "Cancelled") and self.status != previous.status:
			frappe.throw(_("Closed transport requests cannot be reopened."), title=_("Not Permitted"))
		if previous.status != self.status and not is_transport_lifecycle_save():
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
		if cancellation_reason is not None and not isinstance(cancellation_reason, str):
			frappe.throw(_("Invalid {0}.").format(_("Cancellation Reason")))
		cancel_transport(self.name, cancellation_reason)
