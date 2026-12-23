# Copyright (c) 2025, Tacten and contributors

import frappe

from healthcare.healthcare.api.bed_board import get_bed_board, get_bed_board_context
from healthcare.healthcare.bed_management.bed_board_ops import (
	create_inpatient_bed_from_board,
	user_may_create_inpatient_bed,
)
from healthcare.healthcare.bed_management.ward_scope import BED_ADMIN_ROLE
from healthcare.healthcare.doctype.healthcare_service_unit.test_healthcare_service_unit import (
	_test_company_healthcare_root,
	create_beds,
)
from healthcare.tests.utils import HealthcareTestSuite


class TestBedBoardOps(HealthcareTestSuite):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		from frappe.permissions import update_permission_property

		if frappe.db.exists("Role", BED_ADMIN_ROLE):
			update_permission_property("Healthcare Service Unit", BED_ADMIN_ROLE, 0, "create", 1)
		frappe.clear_cache()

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

	def test_bed_administrator_may_open_board_context(self):
		user = "_test_bed_board_admin@example.com"
		if not frappe.db.exists("User", user):
			doc = frappe.get_doc(
				{
					"doctype": "User",
					"email": user,
					"first_name": "Bed Board Admin",
					"send_welcome_email": 0,
					"roles": [{"role": BED_ADMIN_ROLE}],
				}
			)
			doc.insert(ignore_permissions=True)
		else:
			frappe.db.set_value("User", user, "enabled", 1)
		frappe.clear_cache(user=user)
		frappe.set_user(user)
		self.assertTrue(user_may_create_inpatient_bed())
		ctx = get_bed_board_context()
		self.assertTrue(ctx["may_create_inpatient_bed"])
		frappe.set_user("Administrator")

	def test_empty_ward_appears_for_bed_creator(self):
		root = _test_company_healthcare_root()
		empty_ward = frappe.get_doc(
			{
				"doctype": "Healthcare Service Unit",
				"healthcare_service_unit_name": "_Test Empty Board Ward",
				"is_group": 1,
				"parent_healthcare_service_unit": root,
				"company": "_Test Company",
			}
		)
		empty_ward.insert(ignore_permissions=True)
		frappe.set_user("Administrator")
		ward_names = {row["name"] for row in get_bed_board_context()["wards"]}
		self.assertIn(empty_ward.name, ward_names)
		data = get_bed_board(empty_ward.name)
		self.assertEqual(len(data["beds"]), 0)
