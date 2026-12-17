# Copyright (c) 2025, Tacten and contributors
"""pre_model_sync: stash Healthcare Settings hard-block flags before fields are dropped."""

from healthcare.healthcare.bed_management.bed_suitability import stash_legacy_suitability_hard_blocks


def execute():
	stash_legacy_suitability_hard_blocks()
