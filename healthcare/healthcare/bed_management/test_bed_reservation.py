# Copyright (c) 2025, Tacten and contributors

import frappe
from frappe.utils import add_to_date, get_datetime, now_datetime

from healthcare.healthcare.bed_management.bed_reservation import (
	RESERVATION_ACTIVE,
	RESERVATION_EXPIRED,
	expire_due_bed_reservations,
	patient_has_active_reservation_for_bed,
)
from healthcare.healthcare.bed_management.operational_readiness import (
	RESERVED,
	VACANT,
	is_bed_in_open_allocatable_pool,
)
from healthcare.healthcare.doctype.bed_reservation.bed_reservation import (
	extend_bed_reservation,
	release_bed_reservation,
)
from healthcare.healthcare.doctype.healthcare_service_unit.test_healthcare_service_unit import create_beds
from healthcare.healthcare.doctype.inpatient_record.inpatient_record import (
	admit_patient,
	query_allocatable_service_units_for_admission,
	transfer_patient,
)
from healthcare.healthcare.doctype.inpatient_record.test_inpatient_record import create_inpatient
from healthcare.tests.utils import HealthcareTestSuite


class TestBedReservation(HealthcareTestSuite):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.set_single_value("Healthcare Settings", "bed_reservation_enabled", 1)
		frappe.db.set_single_value("Healthcare Settings", "bed_reservation_grace_hours", 4)

	def test_bed_board_shows_active_reservation(self):
		from healthcare.healthcare.api.bed_board import get_bed_board, resolve_board_ward

		frappe.set_user("Administrator")
		bed = create_beds("_Test Reserve Board")[0]
		bed.operational_readiness = VACANT
		bed.save()
		patient = frappe.get_list("Patient", pluck="name")[0]
		expected = add_to_date(now_datetime(), hours=3)
		reservation = create_submitted_reservation(bed.name, patient, expected)
		ward = resolve_board_ward(bed.name) or bed.parent_healthcare_service_unit
		if not ward:
			self.skipTest("Test bed has no ward group for the board.")

		data = get_bed_board(ward)
		row = next(r for r in data["beds"] if r["service_unit"] == bed.name)
		self.assertEqual(row["display_readiness"], RESERVED)
		self.assertIsNotNone(row["reservation"])
		self.assertEqual(row["reservation"]["bed_reservation"], reservation.name)
		self.assertTrue(row["reservation"]["phi_visible"])
		self.assertEqual(row["reservation"]["patient"], patient)

	def test_reservation_sets_reserved_without_occupancy(self):
		bed = create_beds("_Test Reserve Bed")[0]
		bed.operational_readiness = VACANT
		bed.save()
		patient = frappe.get_list("Patient", pluck="name")[0]

		reservation = create_submitted_reservation(bed.name, patient, add_to_date(now_datetime(), hours=2))
		self.assertEqual(
			RESERVED, frappe.db.get_value("Healthcare Service Unit", bed.name, "operational_readiness")
		)
		self.assertFalse(frappe.db.exists("Inpatient Occupancy", {"service_unit": bed.name, "left": 0}))
		self.assertEqual(reservation.status, RESERVATION_ACTIVE)

	def test_draft_reservation_does_not_block_submit(self):
		bed = create_beds("_Test Reserve Draft")[0]
		bed.operational_readiness = VACANT
		bed.save()
		patients = frappe.get_list("Patient", pluck="name", limit=2)
		if len(patients) < 2:
			self.skipTest("Need two patients")
		expected = add_to_date(now_datetime(), hours=3)
		draft = new_reservation_doc(bed.name, patients[0], expected)
		draft.insert(ignore_permissions=True)

		overlap = new_reservation_doc(bed.name, patients[1], expected)
		overlap.insert(ignore_permissions=True)
		overlap.submit()
		self.assertEqual(
			RESERVED, frappe.db.get_value("Healthcare Service Unit", bed.name, "operational_readiness")
		)

	def test_overlapping_reservation_rejected(self):
		bed = create_beds("_Test Reserve Overlap")[0]
		bed.operational_readiness = VACANT
		bed.save()
		patients = frappe.get_list("Patient", pluck="name", limit=2)
		if len(patients) < 2:
			self.skipTest("Need two patients")

		expected = add_to_date(now_datetime(), hours=3)
		create_submitted_reservation(bed.name, patients[0], expected)

		overlap = new_reservation_doc(bed.name, patients[1], expected)
		with self.assertRaises(frappe.ValidationError):
			overlap.submit()

	def test_reserved_bed_allocatable_only_for_linked_patient(self):
		bed = create_beds("_Test Reserve Pool")[0]
		bed.operational_readiness = VACANT
		bed.save()
		patients = frappe.get_list("Patient", pluck="name", limit=2)
		if len(patients) < 2:
			self.skipTest("Need two patients")
		patient, other = patients[0], patients[1]

		create_submitted_reservation(bed.name, patient, add_to_date(now_datetime(), hours=2))
		self.assertFalse(is_bed_in_open_allocatable_pool(bed.name))
		self.assertTrue(is_bed_in_open_allocatable_pool(bed.name, patient=patient))
		self.assertFalse(is_bed_in_open_allocatable_pool(bed.name, patient=other))

	def test_admit_linked_patient_releases_reservation(self):
		bed = create_beds("_Test Reserve Admit")[0]
		bed.operational_readiness = VACANT
		bed.save()
		patient = frappe.get_list("Patient", pluck="name")[0]
		create_submitted_reservation(bed.name, patient, add_to_date(now_datetime(), hours=1))

		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed.name, now_datetime())

		self.assertFalse(patient_has_active_reservation_for_bed(patient, bed.name))
		self.assertTrue(frappe.db.exists("Inpatient Occupancy", {"service_unit": bed.name, "left": 0}))
		self.assertEqual(
			VACANT, frappe.db.get_value("Healthcare Service Unit", bed.name, "operational_readiness")
		)

	def test_expiry_releases_when_no_admission(self):
		bed = create_beds("_Test Reserve Expire")[0]
		bed.operational_readiness = VACANT
		bed.save()
		patient = frappe.get_list("Patient", pluck="name")[0]
		reservation = create_submitted_reservation(bed.name, patient, add_to_date(now_datetime(), hours=2))
		frappe.db.set_value(
			"Bed Reservation", reservation.name, "expires_on", add_to_date(now_datetime(), hours=-1)
		)

		expire_due_bed_reservations()
		self.assertEqual(
			RESERVATION_EXPIRED, frappe.db.get_value("Bed Reservation", reservation.name, "status")
		)
		self.assertEqual(
			"Ready for allocation",
			frappe.db.get_value("Healthcare Service Unit", bed.name, "operational_readiness"),
		)

	def test_bed_board_load_expires_due_reservations(self):
		from healthcare.healthcare.api.bed_board import ALL_WARDS_KEY, get_bed_board

		bed = create_beds("_Test Board Expire")[0]
		bed.operational_readiness = VACANT
		bed.save()
		patient = frappe.get_list("Patient", pluck="name")[0]
		reservation = create_submitted_reservation(bed.name, patient, add_to_date(now_datetime(), hours=2))
		frappe.db.set_value(
			"Bed Reservation", reservation.name, "expires_on", add_to_date(now_datetime(), minutes=-5)
		)
		self.assertEqual(
			RESERVATION_ACTIVE, frappe.db.get_value("Bed Reservation", reservation.name, "status")
		)
		self.assertEqual(
			RESERVED, frappe.db.get_value("Healthcare Service Unit", bed.name, "operational_readiness")
		)

		board = get_bed_board(ALL_WARDS_KEY)
		bed_row = next(row for row in board["beds"] if row["service_unit"] == bed.name)
		self.assertIsNone(bed_row.get("reservation"))
		self.assertEqual(
			RESERVATION_EXPIRED, frappe.db.get_value("Bed Reservation", reservation.name, "status")
		)
		self.assertEqual(
			"Ready for allocation",
			frappe.db.get_value("Healthcare Service Unit", bed.name, "operational_readiness"),
		)

	def test_manual_release_clears_operational_when_patient_in_bed(self):
		bed = create_beds("_Test Reserve Release Occupied")[0]
		bed.operational_readiness = VACANT
		bed.save()
		patient = frappe.get_list("Patient", pluck="name")[0]
		reservation = create_submitted_reservation(bed.name, patient, add_to_date(now_datetime(), hours=2))

		ip_record = create_inpatient(patient)
		row = ip_record.append("inpatient_occupancies", {})
		row.service_unit = bed.name
		row.check_in = now_datetime()
		ip_record.save(ignore_permissions=True)
		frappe.db.set_value("Healthcare Service Unit", bed.name, "occupancy_status", "Occupied")

		release_bed_reservation(reservation.name, reason="Patient already in bed")
		self.assertFalse(patient_has_active_reservation_for_bed(patient, bed.name))
		self.assertEqual(
			VACANT, frappe.db.get_value("Healthcare Service Unit", bed.name, "operational_readiness")
		)

	def test_idempotent_transfer_completes_active_reservation(self):
		bed = create_beds("_Test Reserve Idempotent")[0]
		bed.operational_readiness = VACANT
		bed.save()
		patient = frappe.get_list("Patient", pluck="name")[0]
		create_submitted_reservation(bed.name, patient, add_to_date(now_datetime(), hours=1))

		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed.name, now_datetime())
		self.assertFalse(patient_has_active_reservation_for_bed(patient, bed.name))

		ip_record.reload()
		transfer_patient(ip_record, bed.name, now_datetime())
		self.assertFalse(patient_has_active_reservation_for_bed(patient, bed.name))

	def test_allocatable_query_hides_reserved_bed_from_other_patient(self):
		bed = create_beds("_Test Reserve Query")[0]
		bed.operational_readiness = VACANT
		bed.save()
		patients = frappe.get_list("Patient", pluck="name", limit=2)
		if len(patients) < 2:
			self.skipTest("Need two patients")
		reserved_patient, other = patients[0], patients[1]
		create_submitted_reservation(bed.name, reserved_patient, add_to_date(now_datetime(), hours=2))

		company = frappe.db.get_value("Healthcare Service Unit", bed.name, "company")
		service_unit_type = frappe.db.get_value("Healthcare Service Unit", bed.name, "service_unit_type")
		for_patient = query_allocatable_service_units_for_admission(
			"Healthcare Service Unit",
			bed.name,
			"name",
			0,
			20,
			{
				"patient": reserved_patient,
				"company": company,
				"service_unit_type": service_unit_type,
			},
		)
		for_other = query_allocatable_service_units_for_admission(
			"Healthcare Service Unit",
			bed.name,
			"name",
			0,
			20,
			{
				"patient": other,
				"company": company,
				"service_unit_type": service_unit_type,
			},
		)
		self.assertTrue(any(row[0] == bed.name for row in for_patient))
		self.assertFalse(any(row[0] == bed.name for row in for_other))

	def test_manual_release_is_audited(self):
		bed = create_beds("_Test Reserve Release")[0]
		bed.operational_readiness = VACANT
		bed.save()
		patient = frappe.get_list("Patient", pluck="name")[0]
		reservation = create_submitted_reservation(bed.name, patient, add_to_date(now_datetime(), hours=2))

		release_bed_reservation(reservation.name, reason="Patient admitted elsewhere")
		self.assertTrue(
			frappe.db.exists(
				"Bed Reservation Audit",
				{"bed_reservation": reservation.name, "action": "Manual Release"},
			)
		)

	def test_extend_rejects_window_before_reserved_from(self):
		bed = create_beds("_Test Reserve Extend Bad")[0]
		bed.operational_readiness = VACANT
		bed.save()
		patient = frappe.get_list("Patient", pluck="name")[0]
		reservation = create_submitted_reservation(bed.name, patient, add_to_date(now_datetime(), hours=2))

		with self.assertRaises(frappe.ValidationError):
			extend_bed_reservation(
				reservation.name,
				add_to_date(now_datetime(), hours=-8),
				reason="Should fail",
			)

	def test_extend_reservation_updates_expiry(self):
		bed = create_beds("_Test Reserve Extend")[0]
		bed.operational_readiness = VACANT
		bed.save()
		patient = frappe.get_list("Patient", pluck="name")[0]
		reservation = create_submitted_reservation(bed.name, patient, add_to_date(now_datetime(), hours=2))

		new_admission = add_to_date(now_datetime(), hours=8)
		extend_bed_reservation(reservation.name, new_admission, reason="Delayed transfer")
		expires_on = frappe.db.get_value("Bed Reservation", reservation.name, "expires_on")
		self.assertEqual(get_datetime(expires_on), add_to_date(new_admission, hours=4))

	def test_extend_can_override_overlap_with_reason(self):
		bed = create_beds("_Test Reserve Extend Overlap")[0]
		bed.operational_readiness = VACANT
		bed.save()
		patients = frappe.get_list("Patient", pluck="name", limit=2)
		if len(patients) < 2:
			self.skipTest("Need two patients")

		first_admission = add_to_date(now_datetime(), hours=2)
		first = create_submitted_reservation(bed.name, patients[0], first_admission)
		first_expires = add_to_date(first_admission, hours=4)
		second_admission = add_to_date(first_expires, hours=24)
		create_submitted_reservation_from(bed.name, patients[1], second_admission, first_expires)

		extended_admission = add_to_date(first_expires, hours=20)
		with self.assertRaises(frappe.ValidationError):
			extend_bed_reservation(
				first.name,
				extended_admission,
				reason="Would overlap without override",
			)

		extend_bed_reservation(
			first.name,
			extended_admission,
			reason="Clinical priority extension",
			overlap_override="1",
			overlap_override_reason="Same-day ward capacity plan approved",
		)
		self.assertEqual(
			get_datetime(frappe.db.get_value("Bed Reservation", first.name, "expires_on")),
			add_to_date(extended_admission, hours=4),
		)

	def test_extend_overlap_override_respects_zero_string(self):
		bed = create_beds("_Test Reserve Extend Overlap Zero")[0]
		bed.operational_readiness = VACANT
		bed.save()
		patients = frappe.get_list("Patient", pluck="name", limit=2)
		if len(patients) < 2:
			self.skipTest("Need two patients")

		first_admission = add_to_date(now_datetime(), hours=2)
		first = create_submitted_reservation(bed.name, patients[0], first_admission)
		first_expires = add_to_date(first_admission, hours=4)
		second_admission = add_to_date(first_expires, hours=24)
		create_submitted_reservation_from(bed.name, patients[1], second_admission, first_expires)
		extended_admission = add_to_date(first_expires, hours=20)

		with self.assertRaises(frappe.ValidationError):
			extend_bed_reservation(
				first.name,
				extended_admission,
				reason="String zero must not enable override",
				overlap_override="0",
				overlap_override_reason="Should be ignored",
			)


def new_reservation_doc(service_unit, patient, expected_admission):
	return frappe.get_doc(
		{
			"doctype": "Bed Reservation",
			"service_unit": service_unit,
			"patient": patient,
			"expected_admission": expected_admission,
		}
	)


def create_submitted_reservation(service_unit, patient, expected_admission):
	doc = new_reservation_doc(service_unit, patient, expected_admission)
	doc.insert(ignore_permissions=True)
	doc.submit()
	return doc


def create_submitted_reservation_from(service_unit, patient, expected_admission, reserved_from):
	doc = new_reservation_doc(service_unit, patient, expected_admission)
	doc.reserved_from = reserved_from
	doc.insert(ignore_permissions=True)
	doc.submit()
	return doc
