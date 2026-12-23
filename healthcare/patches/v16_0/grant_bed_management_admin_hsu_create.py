import frappe
from frappe.permissions import update_permission_property

from healthcare.healthcare.bed_management.ward_scope import BED_ADMIN_ROLE


def execute():
	if frappe.db.exists("Role", BED_ADMIN_ROLE):
		update_permission_property("Healthcare Service Unit", BED_ADMIN_ROLE, 0, "create", 1)