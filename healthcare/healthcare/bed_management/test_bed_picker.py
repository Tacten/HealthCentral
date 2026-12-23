# Copyright (c) 2025, Tacten and contributors

from healthcare.healthcare.api.bed_picker import (
	get_bed_allocation_picker,
	get_service_unit_type_capacity,
)
from healthcare.healthcare.doctype.healthcare_service_unit.test_healthcare_service_unit import create_beds
from healthcare.tests.utils import HealthcareTestSuite


class TestBedPicker(HealthcareTestSuite):
	def test_picker_lists_bed_attributes(self):
		bed = create_beds("_Test Picker Attrs")[0]
		bed.bed_category = "ICU"
		bed.isolation_level = "Contact"
		bed.gender_suitability = "Female"
		bed.save()

		patient = self._create_patient("_Test Picker Patient")
		data = get_bed_allocation_picker(patient, bed.company, None)
		row = next(r for r in data["beds"] if r["service_unit"] == bed.name)
		self.assertEqual(row["bed_category"], "ICU")
		self.assertEqual(row["isolation_level"], "Contact")
		self.assertEqual(row["gender_suitability"], "Female")

	def test_picker_includes_equipment_flags(self):
		bed = create_beds("_Test Picker Equipment")[0]
		bed.oxygen_available = 1
		bed.save()

		patient = self._create_patient("_Test Picker Equipment Patient")
		data = get_bed_allocation_picker(patient, bed.company, None)
		row = next(r for r in data["beds"] if r["service_unit"] == bed.name)
		self.assertTrue(row["oxygen_available"])
		self.assertFalse(row["ventilator_available"])

	def test_service_unit_type_capacity_lists_allocatable_counts(self):
		beds = create_beds("_Test Capacity Ward", count=2)
		company = beds[0].company
		patient = self._create_patient("_Test Capacity Patient")

		capacity = get_service_unit_type_capacity(patient, company)
		bed_type = beds[0].service_unit_type
		row = next((item for item in capacity if item["service_unit_type"] == bed_type), None)
		self.assertIsNotNone(row)
		self.assertGreaterEqual(row["total"], 2)
		self.assertGreaterEqual(row["allocatable_count"], 2)

	def _create_patient(self, first_name: str) -> str:
		import frappe

		doc = frappe.get_doc(
			{
				"doctype": "Patient",
				"first_name": first_name,
				"sex": "Female",
				"customer_group": "Individual",
			}
		)
		doc.insert(ignore_permissions=True)
		return doc.name
