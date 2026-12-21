# Copyright (c) 2025, Tacten and contributors

import frappe
from frappe.utils import now_datetime

from healthcare.healthcare.bed_management.inpatient_occupancy_billing import (
	close_invoiced_open_occupancy,
	restore_occupancy_continuity_after_invoice_cancel,
)
from healthcare.healthcare.bed_management.operational_readiness import (
	BLOCKED,
	CLEANING,
	RESERVED,
	VACANT,
)
from healthcare.healthcare.doctype.healthcare_service_unit.test_healthcare_service_unit import create_beds
from healthcare.healthcare.doctype.inpatient_record.inpatient_record import (
	admit_patient,
	check_out_inpatient,
	schedule_discharge,
	transfer_patient,
)
from healthcare.healthcare.doctype.inpatient_record.test_inpatient_record import create_inpatient
from healthcare.healthcare.utils import get_inpatient_services_to_invoice
from healthcare.tests.utils import HealthcareTestSuite


class TestInpatientBedAllocation(HealthcareTestSuite):
	def test_admit_rejects_non_allocatable_operational_state(self):
		bed = create_beds("_Test Admit Blocked")[0]
		bed.operational_readiness = CLEANING
		bed.save()

		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)

		with self.assertRaises(frappe.ValidationError):
			admit_patient(ip_record, bed.name, now_datetime())

	def test_transfer_rejects_reserved_bed(self):
		bed_a = create_beds("_Test Transfer From")[0]
		bed_b = create_beds("_Test Transfer Reserved")[0]
		bed_b.operational_readiness = RESERVED
		bed_b.save()

		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed_a.name, now_datetime())
		ip_record.reload()

		with self.assertRaises(frappe.ValidationError):
			transfer_patient(ip_record, bed_b.name, now_datetime())

	def test_admit_succeeds_on_allocatable_bed_and_marks_occupied(self):
		bed = create_beds("_Test Admit OK")[0]
		bed.operational_readiness = VACANT
		bed.save()

		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)

		admit_patient(ip_record, bed.name, now_datetime())

		self.assertEqual(
			"Occupied", frappe.db.get_value("Healthcare Service Unit", bed.name, "occupancy_status")
		)
		self.assertTrue(frappe.db.exists("Inpatient Occupancy", {"service_unit": bed.name, "left": 0}))

	def test_second_admit_to_same_bed_fails_without_partial_occupancy(self):
		beds = create_beds("_Test Admit Race", count=1)
		bed = beds[0]
		bed.operational_readiness = VACANT
		bed.save()

		patients = frappe.get_list("Patient", pluck="name", limit=2)
		if len(patients) < 2:
			self.skipTest("Need at least two Patient records for concurrency test")

		ip_one = create_inpatient(patients[0])
		ip_one.expected_length_of_stay = 0
		ip_one.save(ignore_permissions=True)
		admit_patient(ip_one, bed.name, now_datetime())

		ip_two = create_inpatient(patients[1])
		ip_two.expected_length_of_stay = 0
		ip_two.save(ignore_permissions=True)

		with self.assertRaises(frappe.ValidationError):
			admit_patient(ip_two, bed.name, now_datetime())

		self.assertEqual(
			1,
			frappe.db.count("Inpatient Occupancy", {"service_unit": bed.name, "left": 0}),
		)

	def test_normal_transfer_allocates_destination_and_frees_source(self):
		bed_a = create_beds("_Test Xfer A")[0]
		bed_b = create_beds("_Test Xfer B")[0]
		for bed in (bed_a, bed_b):
			bed.operational_readiness = VACANT
			bed.save()

		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed_a.name, now_datetime())
		ip_record.reload()

		ip_record.transfer(bed_b.name, now_datetime(), leave_from=bed_a.name)
		ip_record.reload()

		self.assertEqual(
			"Vacant", frappe.db.get_value("Healthcare Service Unit", bed_a.name, "occupancy_status")
		)
		self.assertEqual(
			"Occupied", frappe.db.get_value("Healthcare Service Unit", bed_b.name, "occupancy_status")
		)

	def test_active_occupancy_is_billable_before_checkout(self):
		bed = create_beds("_Test Bill Active Occ")[0]
		bed.operational_readiness = VACANT
		bed.save()

		patient = frappe.get_doc("Patient", frappe.get_list("Patient", pluck="name")[0])
		ip_record = create_inpatient(patient.name)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed.name, now_datetime())

		occupancy_name = frappe.db.get_value(
			"Inpatient Occupancy", {"service_unit": bed.name, "left": 0}, "name"
		)
		services = get_inpatient_services_to_invoice(patient, "_Test Company")
		references = {
			row["reference_name"] for row in services if row["reference_type"] == "Inpatient Occupancy"
		}
		self.assertIn(occupancy_name, references)

	def test_invoicing_open_occupancy_splits_for_later_charges(self):
		bed = create_beds("_Test Split Occ")[0]
		bed.operational_readiness = VACANT
		bed.save()

		patient = frappe.get_doc("Patient", frappe.get_list("Patient", pluck="name")[0])
		ip_record = create_inpatient(patient.name)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed.name, now_datetime())

		first_occ = frappe.db.get_value("Inpatient Occupancy", {"service_unit": bed.name, "left": 0}, "name")
		self.assertTrue(close_invoiced_open_occupancy(first_occ))

		ip_record.reload()
		closed_rows = [row for row in ip_record.inpatient_occupancies if row.left]
		open_rows = [row for row in ip_record.inpatient_occupancies if not row.left]
		self.assertEqual(1, len(closed_rows))
		self.assertEqual(1, len(open_rows))
		self.assertEqual(1, closed_rows[0].invoiced)
		self.assertEqual(0, open_rows[0].invoiced)
		self.assertEqual(bed.name, open_rows[0].service_unit)

	def test_invoice_cancel_restores_unbilled_continuation(self):
		bed = create_beds("_Test Cancel Split Occ")[0]
		bed.operational_readiness = VACANT
		bed.save()

		patient = frappe.get_doc("Patient", frappe.get_list("Patient", pluck="name")[0])
		ip_record = create_inpatient(patient.name)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed.name, now_datetime())

		first_occ = frappe.db.get_value("Inpatient Occupancy", {"service_unit": bed.name, "left": 0}, "name")
		self.assertTrue(close_invoiced_open_occupancy(first_occ))
		ip_record.reload()
		self.assertEqual(2, len(ip_record.inpatient_occupancies))

		restore_occupancy_continuity_after_invoice_cancel(first_occ)
		ip_record.reload()
		self.assertEqual(1, len(ip_record.inpatient_occupancies))
		row = ip_record.inpatient_occupancies[0]
		self.assertEqual(0, row.left)
		self.assertEqual(0, row.invoiced)

	def test_discharge_scheduled_invoice_closes_without_continuation(self):
		bed = create_beds("_Test Final Bill")[0]
		bed.operational_readiness = VACANT
		bed.save()

		patient = frappe.get_doc("Patient", frappe.get_list("Patient", pluck="name")[0])
		ip_record = create_inpatient(patient.name)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed.name, now_datetime())
		schedule_discharge(frappe.as_json({"patient": patient.name}))

		first_occ = frappe.db.get_value("Inpatient Occupancy", {"service_unit": bed.name, "left": 0}, "name")
		self.assertTrue(close_invoiced_open_occupancy(first_occ))

		ip_record.reload()
		row = ip_record.inpatient_occupancies[0]
		self.assertEqual(0, row.left)
		self.assertEqual(1, row.invoiced)
		self.assertEqual(
			"Occupied", frappe.db.get_value("Healthcare Service Unit", bed.name, "occupancy_status")
		)

		check_out_inpatient(ip_record)
		ip_record.save(ignore_permissions=True)
		self.assertEqual(
			"Vacant", frappe.db.get_value("Healthcare Service Unit", bed.name, "occupancy_status")
		)

	def test_admit_rejects_blocked_bed(self):
		bed = create_beds("_Test Admit Blocked")[0]
		bed.operational_readiness = BLOCKED
		bed.operational_readiness_change_reason = "Infection control"
		bed.save()

		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)

		with self.assertRaises(frappe.ValidationError):
			admit_patient(ip_record, bed.name, now_datetime())
