# Copyright (c) 2025, Tacten and contributors

import frappe
from frappe.permissions import add_user_permission

from healthcare.healthcare.bed_management.operational_readiness import (
	BLOCKED,
	RESERVED,
	transition_operational_readiness_with_override,
)
from healthcare.healthcare.bed_management.ward_scope import (
	nursing_ward_scope_applies,
	user_has_bed_admin_permission,
)
from healthcare.healthcare.doctype.healthcare_service_unit.test_healthcare_service_unit import create_beds
from healthcare.tests.test_chart_access import NURSE, TestChartAccess
from healthcare.tests.test_ward_scope import OTHER_WARD
from healthcare.tests.utils import HealthcareTestSuite


class TestBedAuditPermissions(HealthcareTestSuite):
	def setUp(self):
		super().setUp()
		from healthcare.patches.v16_0.setup_bed_management_admin_role import execute

		execute()
		from healthcare.healthcare.doctype.inpatient_record.inpatient_record import admit_patient
		from healthcare.healthcare.doctype.inpatient_record.test_inpatient_record import (
			create_inpatient,
			get_healthcare_service_unit,
		)

		TestChartAccess.make_nurse(self)
		frappe.db.delete("User Permission", {"user": NURSE})
		frappe.db.sql("delete from `tabInpatient Record`")
		self.patient = frappe.get_list("Patient", pluck="name")[0]
		record = create_inpatient(self.patient)
		record.expected_length_of_stay = 0
		record.save(ignore_permissions=True)
		admit_patient(record, get_healthcare_service_unit(), frappe.utils.now_datetime())
		self.admission = record.name

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.delete("User Permission", {"user": NURSE})
		frappe.db.delete("Inpatient Record", {"name": self.admission})

	def test_ward_nurse_cannot_open_out_of_scope_admission(self):
		add_user_permission("Healthcare Service Unit", OTHER_WARD, NURSE, ignore_permissions=True)
		frappe.clear_cache(user=NURSE)
		frappe.set_user(NURSE)
		self.assertTrue(nursing_ward_scope_applies())
		self.assertRaises(frappe.PermissionError, frappe.get_doc, "Inpatient Record", self.admission)

	def test_physician_is_not_limited_by_nursing_ward_rules(self):
		physician = frappe.get_list("User", filters={"enabled": 1}, pluck="name")[0]
		frappe.set_user(physician)
		if "Physician" in frappe.get_roles(physician):
			self.assertFalse(nursing_ward_scope_applies(physician))
		frappe.set_user("Administrator")

	def test_operational_override_requires_reason(self):
		bed = create_beds("_Test Override Bed")[0]
		frappe.db.set_value("Healthcare Service Unit", bed.name, "operational_readiness", BLOCKED)
		self.assertRaises(
			frappe.ValidationError,
			transition_operational_readiness_with_override,
			bed.name,
			RESERVED,
			"",
		)

	def test_operational_override_logs_audit_and_changes_state(self):
		bed = create_beds("_Test Override Audit")[0]
		frappe.db.set_value("Healthcare Service Unit", bed.name, "operational_readiness", BLOCKED)
		transition_operational_readiness_with_override(
			bed.name,
			RESERVED,
			override_reason="Infection control exception documented",
			reason="Hold lifted per policy",
		)
		self.assertEqual(
			RESERVED, frappe.db.get_value("Healthcare Service Unit", bed.name, "operational_readiness")
		)
		self.assertTrue(frappe.db.exists("Bed Management Override Log", {"service_unit": bed.name}))

	def test_nurse_without_override_permission_is_denied(self):
		bed = create_beds("_Test Nurse Override Deny")[0]
		frappe.db.set_value("Healthcare Service Unit", bed.name, "operational_readiness", BLOCKED)
		add_user_permission("Healthcare Service Unit", bed.name, NURSE, ignore_permissions=True)
		frappe.clear_cache(user=NURSE)
		frappe.set_user(NURSE)
		self.assertRaises(
			frappe.PermissionError,
			transition_operational_readiness_with_override,
			bed.name,
			RESERVED,
			"Attempt without override role",
		)
		frappe.set_user("Administrator")

	def test_bed_admin_role_grants_permission(self):
		user = "bed-admin-test@marleyhealth.io"
		if not frappe.db.exists("User", user):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": user,
					"first_name": "BedAdmin",
					"send_welcome_email": 0,
					"roles": [{"role": "Bed Management Administrator"}],
				}
			).insert(ignore_permissions=True)
		frappe.set_user(user)
		self.assertTrue(user_has_bed_admin_permission())
		frappe.set_user("Administrator")
