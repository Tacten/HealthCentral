import frappe


def execute():
	settings = frappe.get_single("Healthcare Settings")
	changed = False
	default_checks = {
		"discharge_barrier_unbilled_services": 1,
		"discharge_barrier_pending_services": 1,
		"discharge_barrier_mandatory_nursing_tasks": 1,
		"discharge_barrier_patient_at_procedure": 1,
		"transfer_approval_mode": "Off",
		"require_transfer_reason": 0,
		"require_transfer_arrival_confirmation": 0,
		"bed_suitability_hard_block_gender": 0,
		"bed_suitability_hard_block_isolation": 0,
		"bed_suitability_hard_block_care_level": 0,
	}
	for fieldname, default in default_checks.items():
		if settings.get(fieldname) in (None, ""):
			settings.set(fieldname, default)
			changed = True
	if changed:
		settings.save(ignore_permissions=True)

	from healthcare.healthcare.bed_management.bed_suitability import (
		apply_settings_hard_blocks_to_catalogue,
	)

	apply_settings_hard_blocks_to_catalogue(settings)
