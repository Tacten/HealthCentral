import frappe
from frappe.permissions import add_permission, update_permission_property

BED_ADMIN_ROLE = "Bed Management Administrator"
HSU_DOCTYPE = "Healthcare Service Unit"


def execute():
	"""Bed operational metadata fields on HSU are permlevel 1; Bed Management Administrator
	only received permlevel 0 in setup_bed_management_admin_role, so the desk form hid them."""
	if not frappe.db.exists("Role", BED_ADMIN_ROLE):
		return
	if frappe.db.get_value(
		"Custom DocPerm", {"parent": HSU_DOCTYPE, "role": BED_ADMIN_ROLE, "permlevel": 1}
	):
		return

	add_permission(HSU_DOCTYPE, BED_ADMIN_ROLE, permlevel=1, ptype="read")
	update_permission_property(HSU_DOCTYPE, BED_ADMIN_ROLE, 1, "write", 1)