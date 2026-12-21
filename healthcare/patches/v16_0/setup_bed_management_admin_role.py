import frappe
from frappe.permissions import add_permission, update_permission_property

from healthcare.healthcare.bed_management.bed_permissions import BED_OVERRIDE_TYPES, DEFAULT_OVERRIDE_ROLES


def execute():
	if not frappe.db.exists("Role", "Bed Management Administrator"):
		frappe.get_doc(
			{"doctype": "Role", "role_name": "Bed Management Administrator", "desk_access": 1}
		).insert(ignore_permissions=True)

	_ensure_role_perm("Healthcare Service Unit", "Bed Management Administrator", read=1, write=1)
	_ensure_role_perm("Healthcare Settings", "Bed Management Administrator", read=1, write=1)
	_ensure_role_perm(
		"Bed Operational Status History", "Bed Management Administrator", read=1, write=0
	)
	_ensure_role_perm("Bed Management Override Log", "Bed Management Administrator", read=1, write=0)

	settings = frappe.get_single("Healthcare Settings")
	existing_types = {row.override_type for row in settings.get("bed_override_permissions") or []}
	changed = False
	for override_type in BED_OVERRIDE_TYPES:
		if override_type in existing_types:
			continue
		settings.append(
			"bed_override_permissions",
			{
				"override_type": override_type,
				"permitted_roles": ", ".join(DEFAULT_OVERRIDE_ROLES.get(override_type, ())),
			},
		)
		changed = True
	if changed:
		settings.save(ignore_permissions=True)


def _ensure_role_perm(doctype, role, *, read=1, write=0, create=0):
	if frappe.db.get_value("Custom DocPerm", {"parent": doctype, "role": role, "permlevel": 0}):
		return

	add_permission(doctype, role, permlevel=0, ptype="read")
	if write:
		update_permission_property(doctype, role, 0, "write", 1)
	if create:
		update_permission_property(doctype, role, 0, "create", 1)
	if not read:
		update_permission_property(doctype, role, 0, "read", 0)
