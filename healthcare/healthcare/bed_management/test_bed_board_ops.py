# Copyright (c) 2025, Tacten and contributors

import frappe

from healthcare.healthcare.api.bed_board import get_bed_board, get_bed_board_context
from healthcare.healthcare.bed_management.bed_board_ops import create_inpatient_bed_from_board
from healthcare.healthcare.doctype.healthcare_service_unit.test_healthcare_service_unit import create_beds
from healthcare.tests.utils import HealthcareTestSuite


class TestBedBoardOps(HealthcareTestSuite):
	def test_board_includes_equipment_flags(self):
		bed = create_beds("_Test Equipment Board")[0]
		bed.oxygen_available = 1
		bed.ventilator_available = 1
		bed.save()

		ward = bed.parent_healthcare_service_unit
		frappe.set_user("Administrator")
		data = get_bed_board(ward)
		row = next(r for r in data["beds"] if r["service_unit"] == bed.name)
		self.assertTrue(row["oxygen_available"])
		self.assertTrue(row["ventilator_available"])

	def test_create_inpatient_bed_from_board(self):
		existing = create_beds("_Test Create Board Ward", count=1)[0]
		ward = existing.parent_healthcare_service_unit
		before = len(
			frappe.get_all(
				"Healthcare Service Unit",
				filters={"parent_healthcare_service_unit": ward, "inpatient_occupancy": 1},
			)
		)

		frappe.set_user("Administrator")
		ctx = get_bed_board_context()
		self.assertTrue(ctx["may_create_inpatient_bed"])

		result = create_inpatient_bed_from_board(
			parent_ward=ward,
			healthcare_service_unit_name="_Test Board New Bed",
			service_unit_type=existing.service_unit_type,
			oxygen_available=1,
		)
		self.assertTrue(result.get("service_unit"))
		doc = frappe.get_doc("Healthcare Service Unit", result["service_unit"])
		self.assertEqual(doc.parent_healthcare_service_unit, ward)
		self.assertEqual(int(doc.oxygen_available), 1)

		after = len(
			frappe.get_all(
				"Healthcare Service Unit",
				filters={"parent_healthcare_service_unit": ward, "inpatient_occupancy": 1},
			)
		)
		self.assertEqual(after, before + 1)
