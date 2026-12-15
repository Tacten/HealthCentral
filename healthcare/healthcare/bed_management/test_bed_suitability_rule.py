# Copyright (c) 2025, Tacten and contributors

import frappe

from healthcare.healthcare.bed_management.bed_suitability import (
	ENFORCEMENT_HARD_BLOCK,
	ENFORCEMENT_WARN,
	RULE_GENDER,
	clear_suitability_rule_cache,
	seed_default_suitability_rules,
)
from healthcare.tests.utils import HealthcareTestSuite


class TestBedSuitabilityRule(HealthcareTestSuite):
	def test_duplicate_rule_per_company_rejected(self):
		company = frappe.defaults.get_global_default("company")
		frappe.db.delete("Bed Suitability Rule", {"company": company})
		clear_suitability_rule_cache()
		seed_default_suitability_rules(company)

		doc = frappe.get_doc(
			{
				"doctype": "Bed Suitability Rule",
				"company": company,
				"rule_type": RULE_GENDER,
				"enabled": 1,
				"enforcement_mode": ENFORCEMENT_WARN,
			}
		)
		with self.assertRaises(frappe.ValidationError):
			doc.insert(ignore_permissions=True)

	def test_catalogue_defaults_to_warn(self):
		company = frappe.defaults.get_global_default("company")
		frappe.db.delete("Bed Suitability Rule", {"company": company})
		clear_suitability_rule_cache()
		seed_default_suitability_rules(company, hard_by_rule={RULE_GENDER: False})

		row = frappe.db.get_value(
			"Bed Suitability Rule",
			{"company": company, "rule_type": RULE_GENDER},
			["enforcement_mode", "enabled"],
			as_dict=True,
		)
		self.assertEqual(row.enforcement_mode, ENFORCEMENT_WARN)
		self.assertTrue(row.enabled)
