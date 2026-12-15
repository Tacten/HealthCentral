# Copyright (c) 2025, Tacten and contributors
"""Seed Bed Suitability Rule catalogue for every company from stashed legacy flags."""

import frappe

from healthcare.healthcare.bed_management.bed_suitability import (
	LEGACY_HARD_BLOCK_STASH_KEY,
	get_stashed_legacy_hard_blocks,
	seed_default_suitability_rules,
)


def execute():
	hard_by_rule = get_stashed_legacy_hard_blocks()
	companies = frappe.get_all("Company", pluck="name")
	if not companies:
		company = frappe.defaults.get_global_default("company")
		if company:
			companies = [company]

	for company in companies:
		seed_default_suitability_rules(company, hard_by_rule=hard_by_rule)

	frappe.cache.delete_value(LEGACY_HARD_BLOCK_STASH_KEY)
