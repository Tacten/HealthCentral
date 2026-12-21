# Copyright (c) 2025, Tacten and contributors

import frappe
from frappe.permissions import add_user_permission

from healthcare.healthcare.bed_management.bed_permissions import (
	DEFAULT_OVERRIDE_ROLES,
	OVERRIDE_OPERATIONAL_READINESS,
)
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
from healthcare.tests.test_ward_scope import OTHER_WARD, WARD
from healthcare.tests.utils import HealthcareTestSuite

BED_ADMIN_USER = "bed-admin-test@marleyhealth.io"
CUSTOM_OVERRIDE_ROLE = "_Test Bed Operational Override"
CUSTOM_OVERRIDE_USER = "bed-override-custom@marleyhealth.io"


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

	def test_ward_nurse_can_open_in_scope_admission(self):
		add_user_permission("Healthcare Service Unit", WARD, NURSE, ignore_permissions=True)
		frappe.clear_cache(user=NURSE)
		frappe.set_user(NURSE)
		self.assertTrue(nursing_ward_scope_applies())
		doc = frappe.get_doc("Inpatient Record", self.admission)
		doc.check_permission("read")
		self.assertEqual(self.admission, doc.name)
		frappe.set_user("Administrator")

	def test_ward_nurse_cannot_open_out_of_scope_admission(self):
		add_user_permission("Healthcare Service Unit", OTHER_WARD, NURSE, ignore_permissions=True)
		frappe.clear_cache(user=NURSE)
		frappe.set_user(NURSE)
		self.assertTrue(nursing_ward_scope_applies())
		doc = frappe.get_doc("Inpatient Record", self.admission)
		self.assertRaises(frappe.PermissionError, doc.check_permission, "read")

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

	def test_failed_transition_does_not_create_override_log(self):
		bed = create_beds("_Test Override Fail Log")[0]
		frappe.db.set_value("Healthcare Service Unit", bed.name, "operational_readiness", BLOCKED)
		before = frappe.db.count("Bed Management Override Log", {"service_unit": bed.name})
		self.assertRaises(
			frappe.ValidationError,
			transition_operational_readiness_with_override,
			bed.name,
			"Not A Valid State",
			"Documented exception",
			reason="unblock",
		)
		after = frappe.db.count("Bed Management Override Log", {"service_unit": bed.name})
		self.assertEqual(before, after)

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
		self._ensure_bed_admin_user()
		frappe.set_user(BED_ADMIN_USER)
		self.assertTrue(user_has_bed_admin_permission())
		frappe.set_user("Administrator")

	def test_bed_admin_can_read_hsu_operational_permlevel(self):
		from healthcare.patches.v16_0.grant_bed_admin_hsu_permlevel_1 import execute as grant_hsu_permlevel

		grant_hsu_permlevel()
		self._ensure_bed_admin_user()
		bed = create_beds("_Test Bed Admin HSU Permlevel")[0]
		frappe.set_user(BED_ADMIN_USER)
		self.assertTrue(
			frappe.has_permission("Healthcare Service Unit", "read", bed.name, permlevel=1)
		)
		doc = frappe.get_doc("Healthcare Service Unit", bed.name)
		self.assertEqual(doc.operational_readiness, doc.get("operational_readiness"))
		frappe.set_user("Administrator")

	def test_bed_admin_can_complete_operational_override(self):
		self._ensure_bed_admin_user()
		bed = create_beds("_Test Bed Admin Override")[0]
		frappe.db.set_value("Healthcare Service Unit", bed.name, "operational_readiness", BLOCKED)
		frappe.set_user(BED_ADMIN_USER)
		transition_operational_readiness_with_override(
			bed.name,
			RESERVED,
			override_reason="Bed admin policy exception",
			reason="Hold lifted",
		)
		self.assertEqual(
			RESERVED, frappe.db.get_value("Healthcare Service Unit", bed.name, "operational_readiness")
		)
		frappe.set_user("Administrator")

	def test_custom_override_role_from_settings_succeeds(self):
		if not frappe.db.exists("Role", CUSTOM_OVERRIDE_ROLE):
			frappe.get_doc({"doctype": "Role", "role_name": CUSTOM_OVERRIDE_ROLE, "desk_access": 1}).insert(
				ignore_permissions=True
			)
		settings = frappe.get_single("Healthcare Settings")
		row = next(
			(
				r
				for r in settings.get("bed_override_permissions") or []
				if r.override_type == "Operational Readiness"
			),
			None,
		)
		self.assertIsNotNone(row)
		row.permitted_roles = CUSTOM_OVERRIDE_ROLE
		settings.save(ignore_permissions=True)
		if not frappe.db.exists("User", CUSTOM_OVERRIDE_USER):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": CUSTOM_OVERRIDE_USER,
					"first_name": "CustomOverride",
					"send_welcome_email": 0,
					"roles": [{"role": CUSTOM_OVERRIDE_ROLE}],
				}
			).insert(ignore_permissions=True)

		bed = create_beds("_Test Custom Role Override")[0]
		frappe.db.set_value("Healthcare Service Unit", bed.name, "operational_readiness", BLOCKED)
		frappe.set_user(CUSTOM_OVERRIDE_USER)
		transition_operational_readiness_with_override(
			bed.name,
			RESERVED,
			override_reason="Role from Healthcare Settings",
			reason="Unblock",
		)
		frappe.set_user("Administrator")
		row.permitted_roles = ", ".join(DEFAULT_OVERRIDE_ROLES[OVERRIDE_OPERATIONAL_READINESS])
		settings.save(ignore_permissions=True)

	def test_unknown_override_role_rejected_on_settings_save(self):
		settings = frappe.get_single("Healthcare Settings")
		row = next(r for r in settings.get("bed_override_permissions") or [] if r.override_type == "Status")
		original = row.permitted_roles
		row.permitted_roles = "_Role That Does Not Exist 9a8f"
		self.assertRaises(frappe.ValidationError, settings.save)
		row.permitted_roles = original

	def _ensure_bed_admin_user(self):
		if frappe.db.exists("User", BED_ADMIN_USER):
			return
		frappe.get_doc(
			{
				"doctype": "User",
				"email": BED_ADMIN_USER,
				"first_name": "BedAdmin",
				"send_welcome_email": 0,
				"roles": [{"role": "Bed Management Administrator"}],
			}
		).insert(ignore_permissions=True)
