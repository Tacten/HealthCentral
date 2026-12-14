# Copyright (c) 2025, Tacten and contributors

import frappe
from frappe.permissions import add_user_permission

from healthcare.healthcare.api.bed_board import get_bed_board, get_bed_board_context
from healthcare.healthcare.doctype.inpatient_record.inpatient_record import admit_patient
from healthcare.healthcare.doctype.inpatient_record.test_inpatient_record import (
	create_inpatient,
	get_healthcare_service_unit,
)
from healthcare.tests.test_chart_access import NURSE
from healthcare.tests.utils import HealthcareTestSuite

WARD = "_Test HSU - Occupancy - _TC"
OTHER_WARD = "_Test HSU - OT - _TC"


class TestBedBoard(HealthcareTestSuite):
	def setUp(self):
		from healthcare.tests.test_chart_access import TestChartAccess

		TestChartAccess.make_nurse(self)
		frappe.db.delete("User Permission", {"user": NURSE})
		frappe.db.sql("delete from `tabInpatient Record`")
		self.patient = frappe.get_list("Patient", pluck="name")[0]
		self.bed = get_healthcare_service_unit()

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
		ward = frappe.db.get_value("Healthcare Service Unit", self.bed, "parent_healthcare_service_unit")
		data = get_bed_board(ward)
		self.assertEqual(data["summary"]["total"], len(data["beds"]))
		counted = sum(data["summary"]["by_operational_readiness"].values())
		self.assertEqual(counted, data["summary"]["total"])

	def test_ward_nurse_sees_phi_for_assigned_ward(self):
		self.assign_nurse_to(WARD)
		ward = frappe.db.get_value("Healthcare Service Unit", self.bed, "parent_healthcare_service_unit")
		data = get_bed_board(ward)
		occupied = next(row for row in data["beds"] if row["service_unit"] == self.bed)
		self.assertTrue(occupied["occupancy"]["phi_visible"])

	def test_ward_nurse_denied_other_ward_without_phi(self):
		self.assign_nurse_to(OTHER_WARD)
		ward = frappe.db.get_value("Healthcare Service Unit", self.bed, "parent_healthcare_service_unit")
		with self.assertRaises(frappe.PermissionError) as err:
			get_bed_board(ward)
		self.assertNotIn(self.patient, str(err.exception))

	def test_context_limits_wards_for_assigned_nurse(self):
		self.assign_nurse_to(WARD)
		context = get_bed_board_context()
		ward_names = {row["name"] for row in context["wards"]}
		default_ward = frappe.db.get_value(
			"Healthcare Service Unit", self.bed, "parent_healthcare_service_unit"
		)
		self.assertIn(default_ward, ward_names)
		self.assertTrue(context["ward_restricted"])
