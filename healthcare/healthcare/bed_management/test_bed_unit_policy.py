# Copyright (c) 2025, Tacten and contributors

import frappe

from healthcare.healthcare.api.bed_board import get_bed_board
from healthcare.healthcare.bed_management.operational_readiness import (
	CLEANING,
	VACANT,
	is_bed_in_open_allocatable_pool,
)
from healthcare.healthcare.doctype.healthcare_service_unit.test_healthcare_service_unit import create_beds
from healthcare.healthcare.doctype.inpatient_record.inpatient_record import admit_patient
from healthcare.healthcare.doctype.inpatient_record.test_inpatient_record import create_inpatient
from healthcare.tests.utils import HealthcareTestSuite


class TestBedUnitPolicy(HealthcareTestSuite):
	def test_attribute_change_writes_history(self):
		bed = create_beds("_Test Bed Attr History")[0]
		bed.bed_category = "ICU"
		bed.save()

		history = frappe.get_all(
			"Bed Attribute History",
			filters={"service_unit": bed.name, "attribute": "bed_category"},
			fields=["previous_value", "new_value"],
		)
		self.assertEqual(len(history), 1)
		self.assertEqual(history[0].new_value, "ICU")

	def test_deactivated_bed_not_in_allocatable_pool(self):
		bed = create_beds("_Test Bed Deactivated Pool")[0]
		self.assertTrue(is_bed_in_open_allocatable_pool(bed.name))

		bed.bed_unit_deactivated = 1
		bed.save()
		self.assertFalse(is_bed_in_open_allocatable_pool(bed.name))

	def test_deactivate_blocked_with_active_admission(self):
		bed = create_beds("_Test Bed Deactivate Block")[0]
		patient = frappe.get_list("Patient", pluck="name")[0]
		record = create_inpatient(patient)
		record.expected_length_of_stay = 0
		record.save(ignore_permissions=True)
		admit_patient(record, bed.name, frappe.utils.now_datetime())

		bed.reload()
		bed.bed_unit_deactivated = 1
		with self.assertRaises(frappe.ValidationError):
			bed.save()

	def test_board_excludes_deactivated_beds(self):
		beds = create_beds("_Test Bed Board Deact", count=2)
		ward = beds[0].parent_healthcare_service_unit
		deactivated = beds[1]
		deactivated.bed_unit_deactivated = 1
		deactivated.save()

		frappe.set_user("Administrator")
		data = get_bed_board(ward)
		names = {row["service_unit"] for row in data["beds"]}
		self.assertIn(beds[0].name, names)
		self.assertNotIn(deactivated.name, names)

	def test_emergency_assign_rejects_deactivated_bed(self):
		from healthcare.healthcare.doctype.emergency_record.test_emergency_record import (
			create_emergency_record,
		)

		bed = create_beds("_Test Bed Emergency Deact")[0]
		bed.bed_unit_deactivated = 1
		bed.save()
		record = create_emergency_record("_Test Patient")
		with self.assertRaises(frappe.ValidationError):
			record.assign_bed(bed.name)

	def test_deactivate_with_cleaning_on_same_save_is_blocked(self):
		bed = create_beds("_Test Bed Deact Cleaning")[0]
		bed.bed_unit_deactivated = 1
		bed.operational_readiness = CLEANING
		with self.assertRaises(frappe.ValidationError):
			bed.save()

	def test_bed_attribute_history_cannot_be_modified(self):
		bed = create_beds("_Test Bed Hist Lock")[0]
		bed.bed_category = "ICU"
		bed.save()
		history_name = frappe.db.get_value(
			"Bed Attribute History", {"service_unit": bed.name}, "name"
		)
		row = frappe.get_doc("Bed Attribute History", history_name)
		row.new_value = "Tampered"
		with self.assertRaises(frappe.ValidationError):
			row.save()

	def test_reactivate_vacant_bed(self):
		bed = create_beds("_Test Bed Reactivate")[0]
		bed.bed_unit_deactivated = 1
		bed.save()
		self.assertFalse(is_bed_in_open_allocatable_pool(bed.name))

		bed.bed_unit_deactivated = 0
		bed.operational_readiness = VACANT
		bed.save()
		self.assertTrue(is_bed_in_open_allocatable_pool(bed.name))
