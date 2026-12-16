# Copyright (c) 2025, Tacten and contributors

import frappe
from frappe.permissions import add_user_permission

from healthcare.healthcare.bed_management.ward_report_scope import get_report_bed_names
from healthcare.healthcare.doctype.healthcare_service_unit.test_healthcare_service_unit import create_beds
from healthcare.healthcare.doctype.inpatient_record.test_inpatient_record import get_healthcare_service_unit
from healthcare.tests.test_chart_access import NURSE, TestChartAccess
from healthcare.tests.test_ward_scope import WARD
from healthcare.tests.utils import HealthcareTestSuite


class TestWardReportScope(HealthcareTestSuite):
	def test_unscoped_admin_sees_all_created_beds(self):
		bed = create_beds("_Test Report Scope Admin")[0].name
		names = get_report_bed_names(user="Administrator")
		self.assertIn(bed, names)

	def test_ward_nurse_with_assignment_includes_ward_bed(self):
		TestChartAccess.make_nurse(self)
		ward_bed = get_healthcare_service_unit()
		add_user_permission("Healthcare Service Unit", WARD, NURSE, ignore_permissions=True)
		frappe.clear_cache(user=NURSE)
		names = get_report_bed_names(user=NURSE)
		frappe.set_user("Administrator")
		frappe.db.delete("User Permission", {"user": NURSE})
		self.assertIn(ward_bed, names)
