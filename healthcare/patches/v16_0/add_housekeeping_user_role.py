import frappe

from healthcare.healthcare.bed_management.housekeeping_task import HOUSEKEEPING_ACTIVE_STATUSES, task_due_by


def execute():
	if not frappe.db.exists("Role", "Housekeeping User"):
		frappe.get_doc(
			{
				"doctype": "Role",
				"role_name": "Housekeeping User",
				"desk_access": 1,
			}
		).insert(ignore_permissions=True)

	if frappe.db.table_exists("tabBed Housekeeping Task"):
		for row in frappe.get_all(
			"Bed Housekeeping Task",
			filters={"status": ["in", list(HOUSEKEEPING_ACTIVE_STATUSES)]},
			fields=["name", "requested_on"],
		):
			requested_on = row.requested_on or frappe.utils.now_datetime()
			frappe.db.set_value(
				"Bed Housekeeping Task",
				row.name,
				{"requested_on": requested_on, "due_by": task_due_by(requested_on)},
				update_modified=False,
			)
