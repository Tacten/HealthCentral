import frappe

from healthcare.healthcare.bed_management.bed_permissions import BED_OVERRIDE_TYPES, DEFAULT_OVERRIDE_ROLES


def execute():
	if not frappe.db.exists("Role", "Bed Management Administrator"):
		frappe.get_doc(
			{"doctype": "Role", "role_name": "Bed Management Administrator", "desk_access": 1}
		).insert(ignore_permissions=True)

	_add_docperm("Healthcare Service Unit", "Bed Management Administrator")
	_add_docperm("Healthcare Settings", "Bed Management Administrator", read=1, write=1)
	_add_docperm("Bed Operational Status History", "Bed Management Administrator")
	_add_docperm("Bed Management Override Log", "Bed Management Administrator")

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


def _add_docperm(doctype, role, *, read=1, write=1, create=0):
	if frappe.db.exists("Custom DocPerm", {"parent": doctype, "role": role}):
		return
	frappe.get_doc(
		{
			"doctype": "Custom DocPerm",
			"parent": doctype,
			"parenttype": "DocType",
			"parentfield": "permissions",
			"role": role,
			"read": read,
			"write": write,
			"create": create,
		}
	).insert(ignore_permissions=True)
