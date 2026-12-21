import frappe


def execute():
	settings = frappe.get_single("Healthcare Settings")
	changed = False
	if settings.bed_capacity_warning_threshold in (None, ""):
		settings.bed_capacity_warning_threshold = 85
		changed = True
	if settings.bed_capacity_critical_threshold in (None, ""):
		settings.bed_capacity_critical_threshold = 95
		changed = True
	if changed:
		settings.save(ignore_permissions=True)
