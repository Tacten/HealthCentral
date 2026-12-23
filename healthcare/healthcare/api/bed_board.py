# Copyright (c) 2025, Tacten and contributors

from __future__ import annotations

from collections import Counter

import frappe
from frappe import _
from frappe.utils import now_datetime, time_diff_in_seconds

from healthcare.healthcare.api.nursing_common import WardScope
from healthcare.healthcare.bed_management.bed_block import (
	build_bed_management_toolbars,
	latest_block_reason,
	user_may_view_block_reason,
)
from healthcare.healthcare.bed_management.bed_unit_policy import may_manage_bed_unit_metadata
from healthcare.healthcare.bed_management.inpatient_ward_access import (
	has_healthcare_service_unit_permission,
)
from healthcare.healthcare.bed_management.operational_readiness import BLOCKED, READY, RESERVED, VACANT
from healthcare.healthcare.bed_management.ward_scope import BED_ADMIN_ROLE

# Board pill label when a patient is in the bed but operational readiness was not updated.
BOARD_OCCUPIED = "Occupied"

BED_BOARD_ADMIN_ROLES = frozenset({"Healthcare Administrator", "System Manager", BED_ADMIN_ROLE})
BOARD_ROLES = BED_BOARD_ADMIN_ROLES | {"Nursing User", "Physician"}
ALL_WARDS_KEY = "__ALL__"


def user_may_pick_any_ward() -> bool:
	return bool(set(frappe.get_roles()).intersection(BED_BOARD_ADMIN_ROLES))


def _user_may_create_inpatient_bed() -> bool:
	from healthcare.healthcare.bed_management.bed_board_ops import user_may_create_inpatient_bed

	return user_may_create_inpatient_bed()


def _assert_board_access() -> None:
	if set(frappe.get_roles()).intersection(BOARD_ROLES):
		return
	frappe.throw(_("You do not have permission to view the bed board."), frappe.PermissionError)


def resolve_board_ward(service_unit: str) -> str | None:
	if not service_unit:
		return None
	unit = frappe.db.get_value(
		"Healthcare Service Unit",
		service_unit,
		["name", "is_group", "parent_healthcare_service_unit"],
		as_dict=True,
	)
	if not unit:
		return None
	if unit.is_group:
		return unit.name

	parent = unit.parent_healthcare_service_unit
	while parent:
		parent_doc = frappe.db.get_value(
			"Healthcare Service Unit",
			parent,
			["name", "is_group", "parent_healthcare_service_unit"],
			as_dict=True,
		)
		if not parent_doc:
			break
		if parent_doc.is_group:
			return parent_doc.name
		parent = parent_doc.parent_healthcare_service_unit
	return unit.name


def list_innermost_ward_groups() -> list[dict]:
	"""Leaf group Healthcare Service Units (wards), with or without beds."""
	wards = frappe.db.sql(
		"""
		select grp.name, grp.healthcare_service_unit_name as label
		from `tabHealthcare Service Unit` grp
		where grp.is_group = 1
			and not exists (
				select 1
				from `tabHealthcare Service Unit` inner_grp
				where inner_grp.is_group = 1
					and inner_grp.lft > grp.lft and inner_grp.rgt < grp.rgt
			)
		order by grp.lft asc
		""",
		as_dict=True,
	)
	return [
		ward
		for ward in wards
		if not (ward.get("label") or ward.get("name") or "").startswith("All Healthcare Service Units")
	]


def list_wards_with_beds() -> list[dict]:
	"""Innermost ward group nodes that contain at least one inpatient bed."""
	return frappe.db.sql(
		"""
		select distinct grp.name, grp.healthcare_service_unit_name as label
		from `tabHealthcare Service Unit` bed
		inner join `tabHealthcare Service Unit` grp
			on grp.lft <= bed.lft and grp.rgt >= bed.rgt and grp.is_group = 1
		where bed.is_group = 0 and bed.inpatient_occupancy = 1
			and not exists (
				select 1
				from `tabHealthcare Service Unit` inner_grp
				where inner_grp.is_group = 1
					and inner_grp.lft > grp.lft and inner_grp.rgt < grp.rgt
					and inner_grp.lft <= bed.lft and inner_grp.rgt >= bed.rgt
			)
		order by grp.lft asc
		""",
		as_dict=True,
	)


def selectable_wards() -> list[dict]:
	scope = WardScope()
	if _user_may_create_inpatient_bed():
		wards = list_innermost_ward_groups()
	else:
		wards = list_wards_with_beds()
	if user_may_pick_any_ward() or not scope.restricted():
		return wards
	return [ward for ward in wards if scope.may_view_ward(ward.name)]


def default_ward_name() -> str | None:
	scope = WardScope()
	options = selectable_wards()
	if not options:
		return None
	if len(options) == 1 and scope.restricted() and not user_may_pick_any_ward():
		return options[0]["name"]
	return ALL_WARDS_KEY


def _beds_in_ward(ward: str) -> list[dict]:
	bounds = frappe.db.get_value("Healthcare Service Unit", ward, ["lft", "rgt"], as_dict=True)
	if not bounds:
		frappe.throw(_("Ward {0} was not found.").format(frappe.bold(ward)))
	return frappe.get_all(
		"Healthcare Service Unit",
		filters={
			"lft": [">=", bounds.lft],
			"rgt": ["<=", bounds.rgt],
			"is_group": 0,
			"inpatient_occupancy": 1,
		},
		fields=[
			"name",
			"healthcare_service_unit_name",
			"operational_readiness",
			"occupancy_status",
			"bed_category",
			"isolation_level",
			"gender_suitability",
			"oxygen_available",
			"ventilator_available",
			"bed_unit_deactivated",
		],
		order_by="lft asc",
	)


def _active_reservations_by_bed(bed_names: list[str]) -> dict[str, dict]:
	if not bed_names:
		return {}
	if not frappe.db.get_single_value("Healthcare Settings", "bed_reservation_enabled"):
		return {}

	from healthcare.healthcare.bed_management.bed_reservation import RESERVATION_ACTIVE

	rows = frappe.get_all(
		"Bed Reservation",
		filters={
			"service_unit": ["in", bed_names],
			"status": RESERVATION_ACTIVE,
			"docstatus": 1,
		},
		fields=["name", "service_unit", "patient", "expected_admission", "expires_on"],
	)
	by_bed: dict[str, dict] = {}
	for row in rows:
		by_bed[row.service_unit] = _reservation_display(row)
	return by_bed


def _reservation_display(row: dict) -> dict:
	scope = WardScope()
	patient = row["patient"]
	payload = {
		"bed_reservation": row["name"],
		"expected_admission": row.get("expected_admission"),
		"expires_on": row.get("expires_on"),
	}
	if scope.allows(patient) and frappe.has_permission("Patient", "read", patient, throw=False):
		payload["phi_visible"] = True
		payload["patient"] = patient
		payload["patient_name"] = frappe.db.get_value("Patient", patient, "patient_name")
	else:
		payload["phi_visible"] = False
	return payload


def _occupancy_by_bed(bed_names: list[str]) -> dict[str, dict]:
	if not bed_names:
		return {}
	rows = frappe.db.sql(
		"""
		select io.service_unit, ir.patient, ir.name as inpatient_record, ir.status as inpatient_status,
			io.check_in
		from `tabInpatient Occupancy` io
		inner join `tabInpatient Record` ir on ir.name = io.parent
		where io.left = 0 and io.service_unit in %(beds)s
		""",
		{"beds": bed_names},
		as_dict=True,
	)
	return {row.service_unit: row for row in rows}


def _patient_display(occupancy: dict) -> dict:
	scope = WardScope()
	patient = occupancy["patient"]
	if not scope.allows(patient):
		return {"occupied": True, "phi_visible": False}
	if not frappe.has_permission("Patient", "read", patient, throw=False):
		return {"occupied": True, "phi_visible": False}

	name = frappe.db.get_value("Patient", patient, "patient_name")
	elapsed_seconds = None
	if occupancy.get("check_in"):
		elapsed_seconds = time_diff_in_seconds(now_datetime(), occupancy["check_in"])

	payload = {
		"occupied": True,
		"phi_visible": True,
		"patient": patient,
		"patient_name": name,
		"inpatient_record": occupancy.get("inpatient_record"),
		"check_in": occupancy.get("check_in"),
		"elapsed_seconds": elapsed_seconds,
	}
	if occupancy.get("inpatient_status") == "Discharge Scheduled":
		payload["discharge_scheduled"] = True
	return payload


def _row_is_physically_occupied(row: dict) -> bool:
	if row.get("occupancy_status") == "Occupied":
		return True
	occupancy = row.get("occupancy")
	return bool(occupancy and occupancy.get("occupied"))


def display_readiness_for_board(row: dict) -> str:
	"""Operational readiness for UI; physical occupancy overrides stale Vacant/Ready."""
	operational = row.get("operational_readiness") or VACANT
	if _row_is_physically_occupied(row) and operational in (VACANT, READY):
		return BOARD_OCCUPIED
	if row.get("reservation") and not _row_is_physically_occupied(row):
		return RESERVED
	return operational


def build_summary(board_rows: list[dict]) -> dict:
	by_state: Counter[str] = Counter()
	for row in board_rows:
		by_state[display_readiness_for_board(row)] += 1
	return {
		"total": len(board_rows),
		"by_operational_readiness": dict(by_state),
		"physically_occupied": sum(1 for row in board_rows if _row_is_physically_occupied(row)),
	}


@frappe.whitelist()
def get_bed_board_context() -> dict:
	_assert_board_access()
	wards = selectable_wards()
	default_ward = default_ward_name()
	scope = WardScope()
	reservation_enabled = bool(frappe.db.get_single_value("Healthcare Settings", "bed_reservation_enabled"))
	return {
		"wards": wards,
		"default_ward": default_ward,
		"all_wards_key": ALL_WARDS_KEY,
		"ward_restricted": scope.restricted() and not user_may_pick_any_ward(),
		"may_pick_ward": user_may_pick_any_ward() or not scope.restricted() or len(wards) > 1,
		"refresh_interval_seconds": 60,
		"may_manage_bed_metadata": False,
		"may_create_inpatient_bed": _user_may_create_inpatient_bed(),
		"bed_reservation_enabled": reservation_enabled,
	}


def _ward_labels() -> dict[str, str]:
	return {ward["name"]: ward.get("label") or ward["name"] for ward in selectable_wards()}


def _beds_for_board(ward: str) -> list[dict]:
	if ward == ALL_WARDS_KEY:
		beds: list[dict] = []
		labels = _ward_labels()
		for ward_row in selectable_wards():
			ward_name = ward_row["name"]
			for bed in _beds_in_ward(ward_name):
				bed["board_ward"] = ward_name
				bed["board_ward_label"] = labels.get(ward_name) or ward_name
				beds.append(bed)
		return beds

	if not user_may_pick_any_ward():
		WardScope().assert_may_view_ward(ward)

	labels = _ward_labels()
	beds = _beds_in_ward(ward)
	for bed in beds:
		bed["board_ward"] = ward
		bed["board_ward_label"] = labels.get(ward) or ward
	return beds


def _filter_beds_for_board_user(beds: list) -> list:
	"""Drop inpatient beds the current user cannot read (e.g. sibling beds in a ward)."""
	filtered: list = []
	for bed in beds:
		if has_healthcare_service_unit_permission(bed, "read") is False:
			continue
		filtered.append(bed)
	return filtered


@frappe.whitelist()
def get_bed_board(ward: str) -> dict:
	_assert_board_access()
	if not ward:
		frappe.throw(_("Choose a ward or view all inpatient beds."))

	if frappe.db.get_single_value("Healthcare Settings", "bed_reservation_enabled"):
		from healthcare.healthcare.bed_management.bed_reservation import expire_due_bed_reservations

		expire_due_bed_reservations()

	beds = _filter_beds_for_board_user(_beds_for_board(ward))
	bed_names = [bed.name for bed in beds]
	occupancy_map = _occupancy_by_bed(bed_names)
	reservation_map = _active_reservations_by_bed(bed_names)
	bed_rows = [
		{
			"name": bed.name,
			"inpatient_occupancy": 1,
			"is_group": 0,
			"operational_readiness": bed.operational_readiness,
			"occupancy_status": bed.occupancy_status,
		}
		for bed in beds
	]
	toolbar_map = build_bed_management_toolbars(
		bed_rows, occupied_service_units=frozenset(occupancy_map.keys())
	)
	board_rows: list[dict] = []

	for bed in beds:
		row = {
			"service_unit": bed.name,
			"label": bed.healthcare_service_unit_name or bed.name,
			"operational_readiness": bed.operational_readiness or VACANT,
			"occupancy_status": bed.occupancy_status,
			"bed_category": bed.get("bed_category") or "General",
			"isolation_level": bed.get("isolation_level") or "None",
			"gender_suitability": bed.get("gender_suitability") or "Any",
			"oxygen_available": bool(bed.get("oxygen_available")),
			"ventilator_available": bool(bed.get("ventilator_available")),
			"bed_unit_deactivated": bool(bed.get("bed_unit_deactivated")),
			"ward": bed.get("board_ward"),
			"ward_label": bed.get("board_ward_label"),
			"occupancy": None,
			"reservation": reservation_map.get(bed.name),
			"toolbar": toolbar_map.get(bed.name, {"start_maintenance": 0, "block_bed": 0, "unblock_bed": 0}),
			"may_manage_bed_metadata": may_manage_bed_unit_metadata(bed.name),
		}
		occ = occupancy_map.get(bed.name)
		if occ:
			row["occupancy"] = _patient_display(occ)
		elif bed.occupancy_status == "Occupied":
			row["occupancy"] = {"occupied": True, "phi_visible": False}
		row["display_readiness"] = display_readiness_for_board(row)
		if row["operational_readiness"] == BLOCKED and user_may_view_block_reason(bed.name):
			reason = latest_block_reason(bed.name)
			if reason:
				row["block_reason"] = reason
		board_rows.append(row)

	summary = build_summary(board_rows)

	from healthcare.healthcare.bed_management.transfer_approval import build_pending_transfer_worklist

	pending_transfers = build_pending_transfer_worklist(ward)

	return {
		"ward": ward,
		"summary": summary,
		"beds": board_rows,
		"pending_transfers": pending_transfers,
		"fetched_at": now_datetime(),
	}
