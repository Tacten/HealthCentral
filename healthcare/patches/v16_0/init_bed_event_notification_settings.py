import frappe

from healthcare.healthcare.bed_management.bed_event_notifications import BED_EVENT_TYPES, DEFAULT_EVENT_ROLES


def execute():
	settings = frappe.get_single("Healthcare Settings")
	if settings.get("bed_event_notification_settings"):
		return

	for event_type in BED_EVENT_TYPES:
		roles = ", ".join(DEFAULT_EVENT_ROLES.get(event_type, ()))
		settings.append(
			"bed_event_notification_settings",
			{
				"event_type": event_type,
				"enable_in_app": 1,
				"enable_email": 0,
				"notify_roles": roles,
			},
		)
	settings.save(ignore_permissions=True)
