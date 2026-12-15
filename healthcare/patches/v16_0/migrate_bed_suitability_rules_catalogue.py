# Copyright (c) 2025, Tacten and contributors

import frappe

from healthcare.healthcare.bed_management.bed_suitability import (
	RULE_CARE_LEVEL,
	RULE_GENDER,
	RULE_ISOLATION,
	seed_default_suitability_rules,
)


def execute():
	company = frappe.defaults.get_global_default("company")
	if not company:
		return

	settings = frappe.get_single("Healthcare Settings")
	hard_by_rule = {
		RULE_GENDER: bool(settings.get("bed_suitability_hard_block_gender")),
		RULE_ISOLATION: bool(settings.get("bed_suitability_hard_block_isolation")),
		RULE_CARE_LEVEL: bool(settings.get("bed_suitability_hard_block_care_level")),
	}
	seed_default_suitability_rules(company, hard_by_rule=hard_by_rule)
