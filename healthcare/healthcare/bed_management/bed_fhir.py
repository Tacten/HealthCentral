# Copyright (c) 2025, Tacten and contributors

"""FHIR export mapping for bed management (ADR 0002). Frappe remains authoritative."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

import frappe
from frappe import _
from frappe.utils import get_datetime

from healthcare.healthcare.bed_management.operational_readiness import (
	BLOCKED,
	CLEANING,
	HELD_FOR_RETURN,
	MAINTENANCE,
	OPERATIONAL_STATES,
	READY,
	RESERVED,
	VACANT,
)

EXTENSION_OPERATIONAL_READINESS = (
	"https://healthcentral.tacten.co/fhir/StructureDefinition/bed-operational-readiness"
)
SYSTEM_V2_0116 = "http://terminology.hl7.org/CodeSystem/v2-0116"
SYSTEM_LOCATION_PHYSICAL_TYPE = "http://terminology.hl7.org/CodeSystem/location-physical-type"
SYSTEM_BED_TASK_TYPE = "https://healthcentral.tacten.co/fhir/CodeSystem/bed-task-type"

EXTENSION_VALUE_BY_STATE: dict[str, str] = {
	READY: "ready-for-allocation",
	RESERVED: "reserved",
	MAINTENANCE: "maintenance",
	BLOCKED: "blocked",
	HELD_FOR_RETURN: "held-for-return",
}

STATE_BY_EXTENSION_VALUE: dict[str, str] = {v: k for k, v in EXTENSION_VALUE_BY_STATE.items()}

V2_0116_BY_STATE: dict[str, tuple[str, str]] = {
	VACANT: ("U", "Unoccupied"),
	READY: ("U", "Unoccupied"),
	RESERVED: ("C", "Closed"),
	CLEANING: ("H", "Housekeeping"),
	MAINTENANCE: ("C", "Closed"),
	BLOCKED: ("C", "Closed"),
	HELD_FOR_RETURN: ("O", "Occupied"),
}

V2_0116_DEFAULT_STATE: dict[str, str] = {
	"U": VACANT,
	"H": CLEANING,
	"C": BLOCKED,
	"O": HELD_FOR_RETURN,
}

TASK_KINDS = frozenset({"cleaning", "maintenance"})


def fhir_logical_id(source: str) -> str:
	return frappe.scrub(source).replace("_", "-")


def fhir_reference(resource_type: str, logical_id: str) -> dict:
	return {"reference": f"{resource_type}/{logical_id}"}


def _iso_datetime(value: datetime | str | None) -> str | None:
	if not value:
		return None
	return get_datetime(value).isoformat()


def _extension_operational_readiness(value_code: str) -> dict:
	return {
		"url": EXTENSION_OPERATIONAL_READINESS,
		"valueCode": value_code,
	}


def _find_operational_extension(extensions: list[dict] | None) -> str | None:
	if not extensions:
		return None
	for item in extensions:
		if item.get("url") == EXTENSION_OPERATIONAL_READINESS:
			return item.get("valueCode")
	return None


def operational_readiness_to_fhir_codings(state: str) -> tuple[dict | None, list[dict]]:
	if state not in OPERATIONAL_STATES:
		frappe.throw(_("Unknown operational readiness state: {0}").format(state))
	code, display = V2_0116_BY_STATE[state]
	operational_status = {"coding": [{"system": SYSTEM_V2_0116, "code": code, "display": display}]}
	extensions: list[dict] = []
	ext_value = EXTENSION_VALUE_BY_STATE.get(state)
	if ext_value:
		extensions.append(_extension_operational_readiness(ext_value))
	return operational_status, extensions


def operational_readiness_from_fhir_location(location: dict) -> str:
	ext_value = _find_operational_extension(location.get("extension"))
	if ext_value:
		state = STATE_BY_EXTENSION_VALUE.get(ext_value)
		if state:
			return state
	codings = (location.get("operationalStatus") or {}).get("coding") or []
	for coding in codings:
		if coding.get("system") == SYSTEM_V2_0116 and coding.get("code"):
			inferred = V2_0116_DEFAULT_STATE.get(coding["code"])
			if inferred:
				return inferred
	return VACANT


def _physical_type_code(doc) -> str:
	if doc.get("inpatient_occupancy"):
		return "bd"
	if doc.get("is_group"):
		return "wa"
	return "ro"


def bed_location_to_fhir(doc) -> dict:
	"""Map Healthcare Service Unit (bed or ward node) to FHIR Location."""
	logical_id = fhir_logical_id(doc.name)
	location: dict[str, Any] = {
		"resourceType": "Location",
		"id": logical_id,
		"status": "active",
		"name": doc.healthcare_service_unit_name or doc.name,
		"mode": "instance",
		"physicalType": {
			"coding": [
				{
					"system": SYSTEM_LOCATION_PHYSICAL_TYPE,
					"code": _physical_type_code(doc),
				}
			]
		},
	}
	parent = doc.get("parent_healthcare_service_unit")
	if parent:
		location["partOf"] = fhir_reference("Location", fhir_logical_id(parent))
	state = doc.get("operational_readiness") or VACANT
	operational_status, extensions = operational_readiness_to_fhir_codings(state)
	location["operationalStatus"] = operational_status
	if extensions:
		location["extension"] = extensions
	return location


def export_location_fhir(service_unit: str) -> dict:
	frappe.has_permission("Healthcare Service Unit", "read", service_unit, throw=True)
	doc = frappe.get_doc("Healthcare Service Unit", service_unit)
	return bed_location_to_fhir(doc)


def export_location_fhir_json(service_unit: str) -> str:
	return json.dumps(export_location_fhir(service_unit), indent=2, sort_keys=True)


def inpatient_occupancy_to_encounter_location(
	occupancy_row: dict,
	*,
	encounter_id: str | None = None,
) -> dict:
	"""Map one Inpatient Occupancy row to Encounter.location entry."""
	encounter_id = encounter_id or occupancy_row.get("parent") or occupancy_row.get("inpatient_record")
	bed = occupancy_row.get("service_unit")
	if not encounter_id or not bed:
		frappe.throw(
			_("Encounter id and service_unit are required for Encounter.location mapping.")
		)
	period: dict[str, str] = {}
	start = _iso_datetime(occupancy_row.get("check_in"))
	if start:
		period["start"] = start
	if occupancy_row.get("left"):
		end = _iso_datetime(occupancy_row.get("check_out"))
		if end:
			period["end"] = end
	entry: dict[str, Any] = {
		"location": {
			**fhir_reference("Location", fhir_logical_id(bed)),
			"display": bed,
		},
		"status": "completed" if period.get("end") else "active",
	}
	if period:
		entry["period"] = period
	return entry


def export_encounter_locations_fhir(inpatient_record: str) -> dict:
	frappe.has_permission("Inpatient Record", "read", inpatient_record, throw=True)
	rows = frappe.get_all(
		"Inpatient Occupancy",
		filters={"parent": inpatient_record},
		fields=["parent", "service_unit", "check_in", "check_out", "left"],
		order_by="check_in",
	)
	logical_id = fhir_logical_id(inpatient_record)
	return {
		"resourceType": "Encounter",
		"id": logical_id,
		"status": "in-progress",
		"location": [inpatient_occupancy_to_encounter_location(row) for row in rows],
	}


def bed_task_to_fhir(
	*,
	task_kind: str,
	bed_service_unit: str,
	status: str = "in-progress",
	inpatient_record: str | None = None,
	task_id: str | None = None,
) -> dict:
	if task_kind not in TASK_KINDS:
		frappe.throw(_("Unsupported bed task kind: {0}").format(task_kind))
	task: dict[str, Any] = {
		"resourceType": "Task",
		"id": fhir_logical_id(task_id or f"{task_kind}-{bed_service_unit}"),
		"status": status,
		"intent": "order",
		"code": {
			"coding": [
				{
					"system": SYSTEM_BED_TASK_TYPE,
					"code": task_kind,
					"display": task_kind.replace("-", " ").title(),
				}
			]
		},
		"focus": fhir_reference("Location", fhir_logical_id(bed_service_unit)),
	}
	if inpatient_record:
		task["for"] = fhir_reference("Encounter", fhir_logical_id(inpatient_record))
	return task


def export_bed_task_fhir(
	task_kind: str,
	bed_service_unit: str,
	*,
	inpatient_record: str | None = None,
) -> dict:
	frappe.has_permission("Healthcare Service Unit", "read", bed_service_unit, throw=True)
	return bed_task_to_fhir(
		task_kind=task_kind,
		bed_service_unit=bed_service_unit,
		inpatient_record=inpatient_record,
	)


def export_fixture_bundle() -> dict:
	"""Representative in-memory fixture for tests (no FHIR server)."""
	ward_id = "fixture-ward-a"
	bed_id = "fixture-bed-1"
	encounter_id = "fixture-ip-1"
	bed_hsu_name = "HSU-FIXTURE-BED-1"
	op_status, extensions = operational_readiness_to_fhir_codings(READY)
	fixture_location: dict[str, Any] = {
		"resourceType": "Location",
		"id": bed_id,
		"status": "active",
		"name": "Fixture Bed 1",
		"mode": "instance",
		"physicalType": {"coding": [{"system": SYSTEM_LOCATION_PHYSICAL_TYPE, "code": "bd"}]},
		"partOf": fhir_reference("Location", ward_id),
		"operationalStatus": op_status,
	}
	if extensions:
		fixture_location["extension"] = extensions
	return {
		"location": fixture_location,
		"encounter": {
			"resourceType": "Encounter",
			"id": encounter_id,
			"status": "in-progress",
			"location": [
				inpatient_occupancy_to_encounter_location(
					{
						"parent": encounter_id,
						"service_unit": bed_hsu_name,
						"check_in": "2026-01-01T10:00:00",
						"left": 0,
					}
				)
			],
		},
		"task": bed_task_to_fhir(
			task_kind="cleaning",
			bed_service_unit=bed_hsu_name,
			inpatient_record=encounter_id,
			task_id="fixture-clean-1",
		),
	}
