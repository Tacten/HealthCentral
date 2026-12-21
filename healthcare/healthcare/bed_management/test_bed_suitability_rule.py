# Copyright (c) 2025, Tacten and contributors

import frappe

from healthcare.healthcare.bed_management.bed_suitability import (
	ENFORCEMENT_HARD_BLOCK,
	ENFORCEMENT_WARN,
	LEGACY_HARD_BLOCK_STASH_KEY,
	RULE_CARE_LEVEL,
	RULE_GENDER,
	RULE_ISOLATION,
	_hard_block_enabled,
	apply_settings_hard_blocks_to_catalogue,
	clear_suitability_rule_cache,
	get_stashed_legacy_hard_blocks,
	seed_default_suitability_rules,
	stash_legacy_suitability_hard_blocks,
)
from healthcare.patches.v16_0.migrate_bed_suitability_rules_catalogue import (
	execute as migrate_catalogue,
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

	def test_migrate_seeds_all_companies_from_stash(self):
		companies = frappe.get_all("Company", pluck="name")
		self.assertTrue(companies)

		frappe.cache.set_value(
			LEGACY_HARD_BLOCK_STASH_KEY,
			{RULE_GENDER: True, RULE_ISOLATION: False, RULE_CARE_LEVEL: False},
		)
		for company in companies:
			frappe.db.delete("Bed Suitability Rule", {"company": company})
		clear_suitability_rule_cache()

		migrate_catalogue()

		for company in companies:
			row = frappe.db.get_value(
				"Bed Suitability Rule",
				{"company": company, "rule_type": RULE_GENDER},
				"enforcement_mode",
			)
			self.assertEqual(row, ENFORCEMENT_HARD_BLOCK)
			self.assertEqual(
				frappe.db.count("Bed Suitability Rule", {"company": company}),
				3,
			)
		self.assertIsNone(frappe.cache.get_value(LEGACY_HARD_BLOCK_STASH_KEY))

	def test_stash_reads_singles_safely(self):
		stash_legacy_suitability_hard_blocks()
		flags = get_stashed_legacy_hard_blocks()
		self.assertIn(RULE_GENDER, flags)
		self.assertIsInstance(flags[RULE_GENDER], bool)

	def test_insert_clears_cached_catalogue_for_company(self):
		company = frappe.defaults.get_global_default("company")
		frappe.db.delete("Bed Suitability Rule", {"company": company})
		clear_suitability_rule_cache()

		from healthcare.healthcare.bed_management.bed_suitability import _catalogue_cache_key

		frappe.cache.set_value(
			_catalogue_cache_key(company),
			{RULE_GENDER: frappe._dict(enabled=1, enforcement_mode=ENFORCEMENT_WARN)},
		)
		self.assertFalse(_hard_block_enabled(RULE_GENDER, company))

		frappe.get_doc(
			{
				"doctype": "Bed Suitability Rule",
				"company": company,
				"rule_type": RULE_GENDER,
				"enabled": 1,
				"enforcement_mode": ENFORCEMENT_HARD_BLOCK,
			}
		).insert(ignore_permissions=True)

		self.assertTrue(_hard_block_enabled(RULE_GENDER, company))

	def test_settings_sync_preserves_company_hard_blocks_when_global_off(self):
		company = frappe.defaults.get_global_default("company")
		frappe.db.delete("Bed Suitability Rule", {"company": company})
		clear_suitability_rule_cache()
		seed_default_suitability_rules(company)
		frappe.db.set_value(
			"Bed Suitability Rule",
			{"company": company, "rule_type": RULE_ISOLATION},
			"enforcement_mode",
			ENFORCEMENT_HARD_BLOCK,
		)
		clear_suitability_rule_cache()

		settings = frappe.get_single("Healthcare Settings")
		settings.bed_suitability_hard_block_gender = 0
		settings.bed_suitability_hard_block_isolation = 0
		settings.bed_suitability_hard_block_care_level = 0
		apply_settings_hard_blocks_to_catalogue(settings)

		mode = frappe.db.get_value(
			"Bed Suitability Rule",
			{"company": company, "rule_type": RULE_ISOLATION},
			"enforcement_mode",
		)
		self.assertEqual(mode, ENFORCEMENT_HARD_BLOCK)

	def test_settings_sync_promotes_catalogue_when_global_on(self):
		company = frappe.defaults.get_global_default("company")
		frappe.db.delete("Bed Suitability Rule", {"company": company})
		clear_suitability_rule_cache()
		seed_default_suitability_rules(company)

		settings = frappe.get_single("Healthcare Settings")
		settings.bed_suitability_hard_block_gender = 1
		settings.bed_suitability_hard_block_isolation = 0
		settings.bed_suitability_hard_block_care_level = 0
		apply_settings_hard_blocks_to_catalogue(settings)

		mode = frappe.db.get_value(
			"Bed Suitability Rule",
			{"company": company, "rule_type": RULE_GENDER},
			"enforcement_mode",
		)
		self.assertEqual(mode, ENFORCEMENT_HARD_BLOCK)
		isolation_mode = frappe.db.get_value(
			"Bed Suitability Rule",
			{"company": company, "rule_type": RULE_ISOLATION},
			"enforcement_mode",
		)
		self.assertEqual(isolation_mode, ENFORCEMENT_WARN)

	def test_stale_cache_cleared_after_commit_on_rule_save(self):
		company = frappe.defaults.get_global_default("company")
		frappe.db.delete("Bed Suitability Rule", {"company": company})
		clear_suitability_rule_cache()

		from healthcare.healthcare.bed_management.bed_suitability import (
			_catalogue_cache_key,
			get_rule_catalogue,
		)

		rule = frappe.get_doc(
			{
				"doctype": "Bed Suitability Rule",
				"company": company,
				"rule_type": RULE_GENDER,
				"enabled": 1,
				"enforcement_mode": ENFORCEMENT_WARN,
			}
		).insert(ignore_permissions=True)
		get_rule_catalogue(company)
		self.assertFalse(_hard_block_enabled(RULE_GENDER, company))

		rule.enforcement_mode = ENFORCEMENT_HARD_BLOCK
		rule.save(ignore_permissions=True)
		frappe.cache.set_value(
			_catalogue_cache_key(company),
			{
				RULE_GENDER: frappe._dict(
					enabled=1,
					enforcement_mode=ENFORCEMENT_WARN,
					rule_type=RULE_GENDER,
				)
			},
		)
		self.assertFalse(_hard_block_enabled(RULE_GENDER, company))

		frappe.db.after_commit.run()
		self.assertTrue(_hard_block_enabled(RULE_GENDER, company))

	def test_company_change_clears_both_company_caches(self):
		from healthcare.healthcare.bed_management.bed_suitability import _catalogue_cache_key

		class Previous:
			company = "_Test Suit Cache Old"

		class Doc:
			company = "_Test Suit Cache New"

			def is_new(self):
				return False

			def get_doc_before_save(self):
				return Previous()

		old_key = _catalogue_cache_key("_Test Suit Cache Old")
		new_key = _catalogue_cache_key("_Test Suit Cache New")
		frappe.cache.set_value(old_key, {"stale": True})
		frappe.cache.set_value(new_key, {"stale": True})
		clear_suitability_rule_cache(Doc())
		self.assertIsNone(frappe.cache.get_value(old_key))
		self.assertIsNone(frappe.cache.get_value(new_key))
