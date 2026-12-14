# Copyright (c) 2025, Tacten and contributors

from __future__ import annotations

import json
from dataclasses import asdict, dataclass

import frappe
from frappe import _

from healthcare.healthcare.bed_management.operational_readiness import is_inpatient_bed

SUITABILITY_OVERRIDE_ROLES = frozenset({"Healthcare Administrator", "System Manager", "Physician"})

RULE_GENDER = "gender"
RULE_ISOLATION = "isolation"
RULE_CARE_LEVEL = "care_level"

ISOLATION_RANK = {"None": 0, "Contact": 1, "Droplet": 2, "Airborne": 3}


class BedSuitabilityWarning(frappe.ValidationError):
	pass


@dataclass(frozen=True)
class SuitabilityFinding:
	rule: str
	message: str
	hard_block: bool


def user_may_override_bed_suitability() -> bool:
	return bool(set(frappe.get_roles()).intersection(SUITABILITY_OVERRIDE_ROLES))


def _settings() -> frappe._dict:
	return frappe.get_cached_doc("Healthcare Settings")


def _hard_block_enabled(rule: str) -> bool:
	fieldmap = {
		RULE_GENDER: "bed_suitability_hard_block_gender",
		RULE_ISOLATION: "bed_suitability_hard_block_isolation",
		RULE_CARE_LEVEL: "bed_suitability_hard_block_care_level",
	}
	fieldname = fieldmap.get(rule)
	return fieldname and bool(_settings().get(fieldname))


def patient_gender_label(inpatient_record) -> str | None:
	gender = inpatient_record.gender
	if gender:
		label = frappe.db.get_value("Gender", gender, "gender")
		if label in ("Male", "Female"):
			return label
		if gender in ("Male", "Female"):
			return gender
	sex = frappe.db.get_value("Patient", inpatient_record.patient, "sex")
	if sex in ("Male", "Female"):
		return sex
	return None


def _expected_bed_category(inpatient_record) -> str | None:
	admission_type = inpatient_record.admission_service_unit_type
	if not admission_type:
		return None
	name = (
		frappe.db.get_value("Healthcare Service Unit Type", admission_type, "service_unit_type") or ""
	).upper()
	if "ICU" in name:
		return "ICU"
	if "ISOLATION" in name:
		return "Isolation"
	if "STEP" in name:
		return "Step-down"
	return "General"


def _bed_attributes(service_unit: str) -> frappe._dict:
	return (
		frappe.db.get_value(
			"Healthcare Service Unit",
			service_unit,
			["bed_category", "isolation_level", "gender_suitability"],
			as_dict=True,
		)
		or frappe._dict()
	)


def evaluate_bed_suitability(inpatient_record, service_unit: str) -> list[SuitabilityFinding]:
	if not is_inpatient_bed(service_unit):
		return []

	bed = _bed_attributes(service_unit)
	if not bed:
		return []

	findings: list[SuitabilityFinding] = []

	gender_need = patient_gender_label(inpatient_record)
	bed_gender = bed.gender_suitability or "Any"
	if bed_gender != "Any" and gender_need and bed_gender != gender_need:
		findings.append(
			SuitabilityFinding(
				rule=RULE_GENDER,
				message=_("Bed {0} is restricted to {1} patients; this patient is {2}.").format(
					frappe.bold(service_unit), bed_gender, gender_need
				),
				hard_block=_hard_block_enabled(RULE_GENDER),
			)
		)

	required_isolation = (getattr(inpatient_record, "required_isolation_level", None) or "None").strip()
	bed_isolation = (bed.isolation_level or "None").strip()
	need_rank = ISOLATION_RANK.get(required_isolation, 0)
	bed_rank = ISOLATION_RANK.get(bed_isolation, 0)
	if need_rank > bed_rank:
		findings.append(
			SuitabilityFinding(
				rule=RULE_ISOLATION,
				message=_(
					"Patient isolation precaution ({0}) exceeds bed isolation capability ({1}) for {2}."
				).format(required_isolation, bed_isolation, frappe.bold(service_unit)),
				hard_block=_hard_block_enabled(RULE_ISOLATION),
			)
		)

	expected_category = _expected_bed_category(inpatient_record)
	bed_category = bed.bed_category or "General"
	if expected_category and bed_category != expected_category:
		findings.append(
			SuitabilityFinding(
				rule=RULE_CARE_LEVEL,
				message=_("Admission expects a {0} bed; {1} is categorised as {2}.").format(
					expected_category, frappe.bold(service_unit), bed_category
				),
				hard_block=_hard_block_enabled(RULE_CARE_LEVEL),
			)
		)

	return findings


def format_suitability_messages(findings: list[SuitabilityFinding]) -> str:
	parts = [finding.message for finding in findings]
	return "<br>".join(parts)


def enforce_bed_suitability(
	inpatient_record,
	service_unit: str,
	*,
	action: str,
	suitability_override_reason: str | None = None,
) -> None:
	findings = evaluate_bed_suitability(inpatient_record, service_unit)
	if not findings:
		return

	hard_findings = [finding for finding in findings if finding.hard_block]
	if hard_findings:
		frappe.throw(
			format_suitability_messages(hard_findings),
			title=_("Bed Suitability Blocked"),
		)

	reason = (suitability_override_reason or "").strip()
	if not reason:
		frappe.throw(
			format_suitability_messages(findings),
			title=_("Bed Suitability Warning"),
			exc=BedSuitabilityWarning,
		)

	if not user_may_override_bed_suitability():
		frappe.throw(
			_("You do not have permission to override bed suitability warnings."),
			frappe.PermissionError,
		)


def record_bed_allocation_audit(
	inpatient_record,
	service_unit: str,
	*,
	action: str,
	findings: list[SuitabilityFinding] | None = None,
	suitability_override_reason: str | None = None,
) -> None:
	findings = findings or []
	frappe.get_doc(
		{
			"doctype": "Bed Allocation Audit",
			"inpatient_record": inpatient_record.name,
			"patient": inpatient_record.patient,
			"service_unit": service_unit,
			"action": action,
			"suitability_override": bool((suitability_override_reason or "").strip()),
			"override_reason": (suitability_override_reason or "").strip() or None,
			"suitability_findings": json.dumps([asdict(f) for f in findings]) if findings else None,
			"allocated_by": frappe.session.user,
			"allocated_on": frappe.utils.now_datetime(),
		}
	).insert(ignore_permissions=True)


@frappe.whitelist()
def preview_bed_suitability(inpatient_record: str, service_unit: str) -> list[dict]:
	doc = frappe.get_doc("Inpatient Record", inpatient_record)
	return [asdict(finding) for finding in evaluate_bed_suitability(doc, service_unit)]
