# Copyright (c) 2025, Tacten and contributors
# For license information, please see license.txt

from __future__ import annotations

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, get_datetime, now_datetime

from healthcare.healthcare.bed_management.bed_reservation import (
	RESERVATION_ACTIVE,
	RESERVATION_CANCELLED,
	RESERVATION_RELEASED,
	apply_bed_reserved,
	assert_bed_reservations_enabled,
	assert_user_may_access_bed_reservation,
	compute_expires_on,
	record_reservation_audit,
	release_bed_from_reservation,
	release_reservation_doc,
	user_may_override_reservation_overlap,
	validate_no_overlap_or_override,
)
from healthcare.healthcare.bed_management.operational_readiness import (
	READY,
	RESERVED,
	VACANT,
	bed_has_active_assignment,
	is_bed_in_open_allocatable_pool,
	is_inpatient_bed,
)


def bed_available_for_reservation_draft(
	service_unit: str,
	*,
	overlap_override: bool,
	overlap_override_reason: str | None,
) -> bool:
	if bed_has_active_assignment(service_unit):
		return False
	if is_bed_in_open_allocatable_pool(service_unit):
		return True
	if (
		overlap_override
		and user_may_override_reservation_overlap()
		and (overlap_override_reason or "").strip()
	):
		operational_state = frappe.db.get_value(
			"Healthcare Service Unit", service_unit, "operational_readiness"
		)
		return operational_state in (VACANT, READY, RESERVED)
	return False


class BedReservation(Document):
	def validate(self):
		assert_bed_reservations_enabled()
		if self.overlap_override and not user_may_override_reservation_overlap():
			frappe.throw(
				_("You do not have permission to override reservation overlaps."),
				frappe.PermissionError,
			)
		if not is_inpatient_bed(self.service_unit):
			frappe.throw(_("Select an inpatient bed to reserve."), title=_("Invalid Bed"))

		self.expires_on = compute_expires_on(self.expected_admission)
		if not self.reserved_from:
			self.reserved_from = now_datetime()

		reserved_from = get_datetime(self.reserved_from)
		expires_on = get_datetime(self.expires_on)
		if expires_on <= reserved_from:
			frappe.throw(_("Expected admission must be before the reservation expiry time."))

		if self.docstatus == 0 or self.is_new():
			validate_no_overlap_or_override(
				self.service_unit,
				reserved_from,
				expires_on,
				exclude_name=self.name if not self.is_new() else None,
				overlap_override=bool(self.overlap_override),
				overlap_override_reason=self.overlap_override_reason,
			)

		if self.docstatus == 1:
			previous = self.get_doc_before_save()
			if previous:
				if get_datetime(self.expected_admission) != get_datetime(previous.expected_admission):
					frappe.throw(
						_("Use Extend Reservation to change expected admission after submit."),
						title=_("Use Extend API"),
					)
				if self.status != previous.status:
					frappe.throw(
						_("Use Release Reservation to change reservation status after submit."),
						title=_("Use Controlled Action"),
					)

		if self.docstatus == 0 and not bed_available_for_reservation_draft(
			self.service_unit,
			overlap_override=bool(self.overlap_override),
			overlap_override_reason=self.overlap_override_reason,
		):
			frappe.throw(
				_("Bed {0} is not available for reservation.").format(frappe.bold(self.service_unit)),
				title=_("Bed Not Available"),
			)

	def on_submit(self):
		frappe.db.get_value("Healthcare Service Unit", self.service_unit, "name", for_update=True)
		if bed_has_active_assignment(self.service_unit):
			frappe.throw(
				_("Bed {0} is no longer available for reservation.").format(frappe.bold(self.service_unit)),
				title=_("Bed Not Available"),
			)

		reserved_from = get_datetime(self.reserved_from)
		expires_on = get_datetime(self.expires_on)
		validate_no_overlap_or_override(
			self.service_unit,
			reserved_from,
			expires_on,
			exclude_name=self.name,
			overlap_override=bool(self.overlap_override),
			overlap_override_reason=self.overlap_override_reason,
		)
		if not bed_available_for_reservation_draft(
			self.service_unit,
			overlap_override=bool(self.overlap_override),
			overlap_override_reason=self.overlap_override_reason,
		):
			frappe.throw(
				_("Bed {0} is not available for reservation.").format(frappe.bold(self.service_unit)),
				title=_("Bed Not Available"),
			)

		apply_bed_reserved(
			self.service_unit,
			reservation_reason=self.notes,
			reserved_until=self.expires_on,
			reserved_for_patient=self.patient,
		)
		record_reservation_audit(self.name, self.service_unit, "Activate", detail=self.notes)
		self.db_set("status", RESERVATION_ACTIVE, update_modified=False)

	def on_cancel(self):
		self.db_set("status", RESERVATION_CANCELLED, update_modified=False)
		record_reservation_audit(self.name, self.service_unit, "Cancel", reason=_("Reservation cancelled."))
		release_bed_from_reservation(self.service_unit, reason=_("Reservation cancelled."))


@frappe.whitelist()
def extend_bed_reservation(
	name: str,
	new_expected_admission: str,
	reason: str | None = None,
	overlap_override: bool | int | str = False,
	overlap_override_reason: str | None = None,
) -> str:
	if not isinstance(name, str):
		frappe.throw(_("Invalid reservation."))
	frappe.only_for(("Healthcare Administrator", "System Manager", "Nursing User"))
	assert_bed_reservations_enabled()
	assert_user_may_access_bed_reservation(name)
	locked = frappe.db.get_value(
		"Bed Reservation",
		name,
		["docstatus", "status"],
		as_dict=True,
		for_update=True,
	)
	if not locked or locked.docstatus != 1 or locked.status != RESERVATION_ACTIVE:
		frappe.throw(_("Only active reservations can be extended."))
	reservation = frappe.get_doc("Bed Reservation", name)

	reason = (reason or "").strip()
	if not reason:
		frappe.throw(_("A reason is required to extend a reservation."), title=_("Reason Required"))

	expected_admission = get_datetime(new_expected_admission)
	expires_on = compute_expires_on(expected_admission)
	if expires_on <= get_datetime(reservation.reserved_from):
		frappe.throw(_("Expected admission must be before the reservation expiry time."))
	validate_no_overlap_or_override(
		reservation.service_unit,
		get_datetime(reservation.reserved_from),
		expires_on,
		exclude_name=reservation.name,
		overlap_override=bool(cint(overlap_override)),
		overlap_override_reason=overlap_override_reason,
	)
	frappe.db.set_value(
		"Bed Reservation",
		reservation.name,
		{
			"expected_admission": expected_admission,
			"expires_on": expires_on,
		},
		update_modified=True,
	)
	record_reservation_audit(reservation.name, reservation.service_unit, "Extend", reason=reason)
	return expires_on


@frappe.whitelist()
def release_bed_reservation(name: str, reason: str | None = None) -> None:
	if not isinstance(name, str):
		frappe.throw(_("Invalid reservation."))
	frappe.only_for(("Healthcare Administrator", "System Manager", "Nursing User"))
	assert_bed_reservations_enabled()
	assert_user_may_access_bed_reservation(name)
	reason = (reason or "").strip()
	if not reason:
		frappe.throw(_("A reason is required to release a reservation."), title=_("Reason Required"))

	locked = frappe.db.get_value(
		"Bed Reservation",
		name,
		["docstatus", "status"],
		as_dict=True,
		for_update=True,
	)
	if not locked or locked.docstatus != 1 or locked.status != RESERVATION_ACTIVE:
		frappe.throw(_("Only active reservations can be released."))

	reservation = frappe.get_doc("Bed Reservation", name)

	release_reservation_doc(
		reservation,
		status=RESERVATION_RELEASED,
		reason=reason,
		action="Manual Release",
	)
