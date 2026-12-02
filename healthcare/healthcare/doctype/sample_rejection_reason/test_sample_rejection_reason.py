# Copyright (c) 2026, healthcare and Contributors
# See license.txt

import frappe
from frappe.tests import IntegrationTestCase

DOCTYPE = "Sample Rejection Reason"


class TestSampleRejectionReason(IntegrationTestCase):
	def make_reason(self, reason_code="HEMOLYZED", **kwargs):
		doc = frappe.get_doc(
			{
				"doctype": DOCTYPE,
				"reason_code": reason_code,
				"reason_description": kwargs.pop("reason_description", "Sample is hemolyzed"),
				**kwargs,
			}
		)
		return doc.insert()

	def test_successful_creation(self):
		doc = self.make_reason("CLOTTED_SAMPLE", reason_description="Visible clot in tube")
		self.assertEqual(doc.name, "CLOTTED_SAMPLE")
		self.assertTrue(frappe.db.exists(DOCTYPE, "CLOTTED_SAMPLE"))
		self.assertEqual(doc.reason_description, "Visible clot in tube")

	def test_whitespace_is_trimmed_from_reason_code(self):
		doc = self.make_reason("  LIPEMIC  ")
		self.assertEqual(doc.reason_code, "LIPEMIC")
		self.assertEqual(doc.name, "LIPEMIC")
		self.assertEqual(frappe.db.get_value(DOCTYPE, "LIPEMIC", "reason_code"), "LIPEMIC")

	def test_reason_code_is_converted_to_uppercase(self):
		doc = self.make_reason("insufficient_volume")
		self.assertEqual(doc.reason_code, "INSUFFICIENT_VOLUME")
		self.assertEqual(doc.name, "INSUFFICIENT_VOLUME")
		self.assertEqual(
			frappe.db.get_value(DOCTYPE, "INSUFFICIENT_VOLUME", "reason_code"), "INSUFFICIENT_VOLUME"
		)

	def test_empty_or_whitespace_reason_code_is_rejected(self):
		for value in ("", "   ", "\t\n"):
			with self.subTest(reason_code=repr(value)):
				doc = frappe.get_doc(
					{"doctype": DOCTYPE, "reason_code": value, "reason_description": "Some description"}
				)
				self.assertRaises(frappe.ValidationError, doc.insert)

	def test_duplicate_reason_code_is_prevented(self):
		self.make_reason("DUPLICATE_CODE")
		self.assertRaises(frappe.DuplicateEntryError, self.make_reason, "duplicate_code")
		self.assertRaises(frappe.DuplicateEntryError, self.make_reason, " DUPLICATE_CODE ")

	def test_required_fields_are_validated(self):
		missing_description = frappe.get_doc({"doctype": DOCTYPE, "reason_code": "NO_DESCRIPTION"})
		self.assertRaises(frappe.MandatoryError, missing_description.insert)

		missing_code = frappe.get_doc({"doctype": DOCTYPE, "reason_description": "No code given"})
		self.assertRaises(frappe.ValidationError, missing_code.insert)

	def test_check_field_defaults(self):
		doc = self.make_reason("DEFAULTS_CHECK")
		self.assertEqual(doc.requires_recollection, 0)
		self.assertEqual(doc.active, 1)

		meta = frappe.get_meta(DOCTYPE)
		self.assertEqual(meta.get_field("requires_recollection").default, "0")
		self.assertEqual(meta.get_field("active").default, "1")

	def test_role_based_permission_configuration(self):
		perms = {}
		for row in frappe.get_meta(DOCTYPE).permissions:
			perms.setdefault(row.role, row)

		system_manager = perms["System Manager"]
		for right in ("read", "write", "create", "delete"):
			self.assertTrue(system_manager.get(right), f"System Manager missing {right}")

		healthcare_admin = perms["Healthcare Administrator"]
		for right in ("read", "write", "create", "delete"):
			self.assertTrue(healthcare_admin.get(right), f"Healthcare Administrator missing {right}")

		for role in ("Lab Supervisor", "Laboratory User"):
			row = perms[role]
			self.assertTrue(row.read, f"{role} should have read")
			for right in ("write", "create", "delete"):
				self.assertFalse(row.get(right), f"{role} should not have {right}")
