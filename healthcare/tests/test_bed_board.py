# Copyright (c) 2025, Tacten and contributors

import frappe
from frappe.permissions import add_user_permission

from healthcare.healthcare.api.bed_board import (
	ALL_WARDS_KEY,
	get_bed_board,
	get_bed_board_context,
)
from healthcare.healthcare.doctype.healthcare_service_unit.test_healthcare_service_unit import (
	create_beds,
)
from healthcare.healthcare.doctype.inpatient_record.inpatient_record import admit_patient
from healthcare.healthcare.doctype.inpatient_record.test_inpatient_record import create_inpatient
from healthcare.tests.test_chart_access import NURSE
from healthcare.tests.utils import HealthcareTestSuite

OTHER_WARD = "_Test HSU - OT - _TC"


class TestBedBoard(HealthcareTestSuite):
	def setUp(self):
		from healthcare.tests.test_chart_access import TestChartAccess

		TestChartAccess.make_nurse(self)
		frappe.db.delete("User Permission", {"user": NURSE})
		frappe.db.sql("delete from `tabInpatient Record`")
		self.patient = frappe.get_list("Patient", pluck="name")[0]
		self.bed_doc = create_beds("_Test Bed Board Ward - _TC", count=1)[0]
		self.bed = self.bed_doc.name
		self.ward = self.bed_doc.parent_healthcare_service_unit

		record = create_inpatient(self.patient)
		record.expected_length_of_stay = 0
		record.save(ignore_permissions=True)
		record.reload()
		admit_patient(record, self.bed, frappe.utils.now_datetime())
		self.admission = record.name

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.delete("User Permission", {"user": NURSE})
		frappe.db.delete("Inpatient Record", {"name": self.admission})
		frappe.db.set_value("Patient", self.patient, {"inpatient_record": None, "inpatient_status": None})
		frappe.clear_cache(user=NURSE)

	def assign_nurse_to(self, unit):
		add_user_permission("Healthcare Service Unit", unit, NURSE, ignore_permissions=True)
		frappe.clear_cache(user=NURSE)
		frappe.set_user(NURSE)

	def test_summary_reconciles_with_bed_list(self):
		frappe.set_user("Administrator")
		data = get_bed_board(self.ward)
		self.assertEqual(data["summary"]["total"], len(data["beds"]))
		counted = sum(data["summary"]["by_operational_readiness"].values())
		self.assertEqual(counted, data["summary"]["total"])

	def test_ward_nurse_sees_phi_for_assigned_ward(self):
		self.assign_nurse_to(self.ward)
		data = get_bed_board(self.ward)
		occupied = next(row for row in data["beds"] if row["service_unit"] == self.bed)
		self.assertTrue(occupied["occupancy"]["phi_visible"])
		self.assertEqual(occupied["display_readiness"], "Occupied")
		self.assertNotEqual(occupied["display_readiness"], occupied["operational_readiness"])

	def test_summary_counts_occupied_beds_separately_from_vacant(self):
		frappe.set_user("Administrator")
		data = get_bed_board(self.ward)
		by_state = data["summary"]["by_operational_readiness"]
		self.assertGreater(by_state.get("Occupied", 0), 0)
		self.assertEqual(data["summary"]["physically_occupied"], by_state.get("Occupied", 0))

	def test_ward_nurse_denied_other_ward_without_phi(self):
		self.assign_nurse_to(OTHER_WARD)
		with self.assertRaises(frappe.PermissionError) as err:
			get_bed_board(self.ward)
		self.assertNotIn(self.patient, str(err.exception))

	def test_context_limits_wards_for_assigned_nurse(self):
		self.assign_nurse_to(self.ward)
		context = get_bed_board_context()
		ward_names = {row["name"] for row in context["wards"]}
		self.assertIn(self.ward, ward_names)
		self.assertTrue(context["ward_restricted"])

	def test_administrator_may_open_any_ward_with_beds(self):
		frappe.set_user("Administrator")
		other_wards = [row["name"] for row in get_bed_board_context()["wards"] if row["name"] != self.ward]
		if not other_wards:
			self.skipTest("No second ward with beds on this site.")
		get_bed_board(other_wards[0])

	def test_context_defaults_to_all_wards_for_admin(self):
		frappe.set_user("Administrator")
		context = get_bed_board_context()
		self.assertEqual(context["default_ward"], ALL_WARDS_KEY)
		self.assertEqual(context["all_wards_key"], ALL_WARDS_KEY)

	def test_all_wards_returns_beds_with_ward_labels(self):
		frappe.set_user("Administrator")
		data = get_bed_board(ALL_WARDS_KEY)
		self.assertEqual(data["summary"]["total"], len(data["beds"]))
		self.assertGreater(data["summary"]["total"], 0)
		for row in data["beds"]:
			self.assertTrue(row.get("ward"))
			self.assertTrue(row.get("ward_label"))

	def test_single_ward_nurse_defaults_to_assigned_ward(self):
		self.assign_nurse_to(self.ward)
		context = get_bed_board_context()
		self.assertEqual(context["default_ward"], self.ward)

	def test_all_wards_respects_ward_scope_for_nurse(self):
		self.assign_nurse_to(self.ward)
		data = get_bed_board(ALL_WARDS_KEY)
		ward_names = {row["ward"] for row in data["beds"]}
		self.assertIn(self.ward, ward_names)
		self.assertNotIn(OTHER_WARD, ward_names)

	def test_nurse_assigned_one_bed_does_not_see_sibling_beds(self):
		siblings = create_beds("_Test Bed Board Sibling Scope", count=2)
		bed_a, bed_b = siblings[0], siblings[1]
		ward = bed_a.parent_healthcare_service_unit
		self.assertEqual(ward, bed_b.parent_healthcare_service_unit)
		add_user_permission("Healthcare Service Unit", bed_a.name, NURSE, ignore_permissions=True)
		frappe.clear_cache(user=NURSE)
		frappe.set_user(NURSE)
		data = get_bed_board(ward)
		visible = {row["service_unit"] for row in data["beds"]}
		self.assertIn(bed_a.name, visible)
		self.assertNotIn(bed_b.name, visible)
