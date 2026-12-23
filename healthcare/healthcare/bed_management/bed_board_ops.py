# Copyright (c) 2025, Tacten and contributors

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import cint

from healthcare.healthcare.api.nursing_common import WardScope
from healthcare.healthcare.bed_management.bed_unit_policy import cint_inpatient
from healthcare.healthcare.bed_management.ward_scope import BED_ADMIN_ROLE

CREATE_INPATIENT_BED_ROLES = frozenset({"Healthcare Administrator", "System Manager", BED_ADMIN_ROLE})


def user_may_create_inpatient_bed() -> bool:
	if not set(frappe.get_roles()).intersection(CREATE_INPATIENT_BED_ROLES):
		return False
	return bool(frappe.has_permission("Healthcare Service Unit", "create"))


def assert_may_create_inpatient_bed_under_ward(parent_ward: str) -> None:
	if not user_may_create_inpatient_bed():
		frappe.throw(_("You do not have permission to add inpatient beds."), frappe.PermissionError)

	from healthcare.healthcare.api.bed_board import ALL_WARDS_KEY

	if not parent_ward or parent_ward == ALL_WARDS_KEY:
		frappe.throw(_("Choose a ward before adding a bed."), title=_("Ward required"))

	ward = frappe.db.get_value(
		"Healthcare Service Unit",
		parent_ward,
		["name", "is_group", "company"],
		as_dict=True,
	)
	if not ward or not ward.is_group:
		frappe.throw(_("{0} is not a ward (group service unit).").format(frappe.bold(parent_ward)))

	from healthcare.healthcare.api.bed_board import user_may_pick_any_ward

	if not user_may_pick_any_ward():
		WardScope().assert_may_view_ward(parent_ward)


@frappe.whitelist()
def get_inpatient_service_unit_types() -> list[dict]:
	_assert_create_bed_access()
	return frappe.get_all(
		"Healthcare Service Unit Type",
		filters={"inpatient_occupancy": 1},
		fields=["name"],
		order_by="name asc",
	)


def _assert_create_bed_access() -> None:
	if not user_may_create_inpatient_bed():
		frappe.throw(_("You do not have permission to add inpatient beds."), frappe.PermissionError)


@frappe.whitelist()
def create_inpatient_bed_from_board(
	parent_ward: str,
	healthcare_service_unit_name: str,
	service_unit_type: str,
	bed_category: str | None = "General",
	isolation_level: str | None = "None",
	gender_suitability: str | None = "Any",
	oxygen_available: int | str | None = 0,
	ventilator_available: int | str | None = 0,
) -> dict:
	"""Create a single inpatient bed under the ward shown on the bed board."""
	assert_may_create_inpatient_bed_under_ward(parent_ward)

	name = (healthcare_service_unit_name or "").strip()
	if not name:
		frappe.throw(_("Bed name is required."), title=_("Missing name"))
	if not service_unit_type:
		frappe.throw(_("Bed type is required."), title=_("Missing bed type"))

	if not cint(
		frappe.db.get_value("Healthcare Service Unit Type", service_unit_type, "inpatient_occupancy")
	):
		frappe.throw(
			_("Service unit type {0} is not an inpatient bed type.").format(frappe.bold(service_unit_type)),
			title=_("Invalid bed type"),
		)

	company = frappe.db.get_value("Healthcare Service Unit", parent_ward, "company")
	doc = frappe.get_doc(
		{
			"doctype": "Healthcare Service Unit",
			"healthcare_service_unit_name": name,
			"parent_healthcare_service_unit": parent_ward,
			"service_unit_type": service_unit_type,
			"company": company,
			"bed_category": bed_category or "General",
			"isolation_level": isolation_level or "None",
			"gender_suitability": gender_suitability or "Any",
			"oxygen_available": int(oxygen_available or 0),
			"ventilator_available": int(ventilator_available or 0),
		}
	)
	doc.insert()
	if not cint_inpatient(doc):
		doc.delete(ignore_permissions=True)
		frappe.throw(
			_("The selected bed type does not create an inpatient bed."), title=_("Invalid bed type")
		)

	return {
		"service_unit": doc.name,
		"label": doc.healthcare_service_unit_name or doc.name,
	}
