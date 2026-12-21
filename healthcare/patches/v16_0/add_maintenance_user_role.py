import frappe


def execute():
	if not frappe.db.exists("Role", "Maintenance User"):
		frappe.get_doc(
			{
				"doctype": "Role",
				"role_name": "Maintenance User",
				"desk_access": 1,
			}
		).insert(ignore_permissions=True)
