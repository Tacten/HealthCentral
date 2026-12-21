# Copyright (c) 2025, Tacten and contributors
# For license information, please see license.txt

from __future__ import annotations

import json
from dataclasses import asdict, dataclass

import frappe
from frappe import _

from healthcare.healthcare.bed_management.bed_permissions import OVERRIDE_SUITABILITY, user_may_override
from healthcare.healthcare.bed_management.operational_readiness import bed_change_actor, is_inpatient_bed

RULE_GENDER = "gender"
RULE_ISOLATION = "isolation"
RULE_CARE_LEVEL = "care_level"

ISOLATION_RANK = {"None": 0, "Contact": 1, "Droplet": 2, "Airborne": 3}

ENFORCEMENT_WARN = "Warn"
ENFORCEMENT_HARD_BLOCK = "Hard Block"

CATALOGUE_CACHE_KEY = "bed_suitability_rule_catalogue"
LEGACY_HARD_BLOCK_STASH_KEY = "bed_suitability_legacy_hard_blocks"


class BedSuitabilityWarning(frappe.ValidationError):
	pass


@dataclass(frozen=True)
class SuitabilityFinding:
	rule: str
	message: str
	hard_block: bool


def user_may_override_bed_suitability() -> bool:
	return user_may_override(OVERRIDE_SUITABILITY)


def _catalogue_cache_key(company: str) -> str:
	return f"{CATALOGUE_CACHE_KEY}:{company}"


def _companies_for_cache_invalidation(doc) -> set[str]:
	companies_to_clear: set[str] = set()
	company = getattr(doc, "company", None)
	if company:
		companies_to_clear.add(company)
	if not doc.is_new():
		previous = doc.get_doc_before_save()
		if previous and previous.company:
			companies_to_clear.add(previous.company)
	return companies_to_clear


def _delete_catalogue_cache(companies: set[str] | None = None) -> None:
	if companies:
		for name in companies:
			frappe.cache.delete_value(_catalogue_cache_key(name))
		return
	for name in frappe.get_all("Company", pluck="name"):
		frappe.cache.delete_value(_catalogue_cache_key(name))


def clear_suitability_rule_cache(doc=None, method=None) -> None:
	"""Clear catalogue cache for affected companies (including after a company move).

	Clears immediately and again after commit so a concurrent reader cannot leave
	stale catalogue data cached from the pre-commit database state.
	"""
	if doc is None:
		_delete_catalogue_cache()

		def _clear_after_commit() -> None:
			_delete_catalogue_cache()

		frappe.db.after_commit.add(_clear_after_commit)
		return

	companies = _companies_for_cache_invalidation(doc)
	if companies:
		_delete_catalogue_cache(companies)
	else:
		_delete_catalogue_cache()

	company_names = frozenset(companies)

	def _clear_after_commit() -> None:
		_delete_catalogue_cache(set(company_names) if company_names else None)

	frappe.db.after_commit.add(_clear_after_commit)


def _load_catalogue_for_company(company: str) -> dict[str, frappe._dict]:
	if not company or not frappe.db.table_exists("Bed Suitability Rule"):
		return {}
	rows = frappe.get_all(
		"Bed Suitability Rule",
		filters={"company": company},
		fields=["rule_type", "enabled", "enforcement_mode"],
	)
	return {row.rule_type: row for row in rows}


def get_rule_catalogue(company: str | None) -> dict[str, frappe._dict]:
	company = company or frappe.defaults.get_global_default("company")
	if not company:
		return {}

	cache_key = _catalogue_cache_key(company)
	cached = frappe.cache.get_value(cache_key)
	if cached is not None:
		return cached

	catalogue = _load_catalogue_for_company(company)
	frappe.cache.set_value(cache_key, catalogue)
	return catalogue


def seed_default_suitability_rules(company: str, *, hard_by_rule: dict[str, bool] | None = None) -> None:
	hard_by_rule = hard_by_rule or {}
	for rule_type in (RULE_GENDER, RULE_ISOLATION, RULE_CARE_LEVEL):
		if frappe.db.exists("Bed Suitability Rule", {"company": company, "rule_type": rule_type}):
			continue
		frappe.get_doc(
			{
				"doctype": "Bed Suitability Rule",
				"company": company,
				"rule_type": rule_type,
				"enabled": 1,
				"enforcement_mode": ENFORCEMENT_HARD_BLOCK
				if hard_by_rule.get(rule_type)
				else ENFORCEMENT_WARN,
			}
		).insert(ignore_permissions=True)
	clear_suitability_rule_cache()


def seed_suitability_rules_for_company(doc, _method=None) -> None:
	"""Ensure new companies get the default warn catalogue."""
	if not doc or not doc.name:
		return
	if not frappe.db.table_exists("Bed Suitability Rule"):
		return
	seed_default_suitability_rules(doc.name)


def read_legacy_hard_block_flags() -> dict[str, bool]:
	"""Read Healthcare Settings Singles flags (safe before or after field removal).

	Uses raw SQL because ``tabSingles`` has no standard DocType metadata columns,
	so ``frappe.db.get_value("Singles", ...)`` fails with ORDER BY creation.
	"""
	fieldmap = {
		RULE_GENDER: "bed_suitability_hard_block_gender",
		RULE_ISOLATION: "bed_suitability_hard_block_isolation",
		RULE_CARE_LEVEL: "bed_suitability_hard_block_care_level",
	}
	hard_by_rule: dict[str, bool] = {}
	for rule, fieldname in fieldmap.items():
		value = frappe.db.sql(
			"select value from tabSingles where doctype=%s and field=%s",
			("Healthcare Settings", fieldname),
		)
		raw = value[0][0] if value else None
		hard_by_rule[rule] = bool(int(raw or 0))
	return hard_by_rule


def stash_legacy_suitability_hard_blocks() -> None:
	"""pre_model_sync: preserve Singles values before Healthcare Settings fields drop."""
	frappe.cache.set_value(LEGACY_HARD_BLOCK_STASH_KEY, read_legacy_hard_block_flags())


def get_stashed_legacy_hard_blocks() -> dict[str, bool]:
	stashed = frappe.cache.get_value(LEGACY_HARD_BLOCK_STASH_KEY)
	if isinstance(stashed, dict):
		return stashed
	return read_legacy_hard_block_flags()


def _legacy_hard_block_enabled(rule: str) -> bool:
	return bool(read_legacy_hard_block_flags().get(rule))


def _catalogue_configured_for_company(company: str | None) -> bool:
	"""True when this company has at least one Bed Suitability Rule row."""
	if not company:
		return False
	return bool(get_rule_catalogue(company))


def _any_suitability_rules_exist() -> bool:
	if not frappe.db.table_exists("Bed Suitability Rule"):
		return False
	return bool(frappe.get_all("Bed Suitability Rule", limit=1, pluck="name"))


def _rule_is_enabled(rule: str, company: str | None) -> bool:
	"""Missing rule types stay enabled (default warn). Disable only via enabled=0."""
	catalogue = get_rule_catalogue(company)
	row = catalogue.get(rule)
	if row is not None:
		return bool(row.enabled)
	return True


def _hard_block_enabled(rule: str, company: str | None) -> bool:
	"""Whether a mismatch for ``rule`` must block commit (no override reason).

	| Catalogue row for company+rule | Hard block |
	|--------------------------------|------------|
	| Present, enabled, Hard Block   | Yes        |
	| Present, warn or disabled      | No         |
	| Missing, company has other rules | No (warn) |
	| Missing, no rules globally     | Legacy Healthcare Settings flag |

	Healthcare Settings hard-block checkboxes apply directly. Saving a checkbox as
	on promotes catalogue rows via ``apply_settings_hard_blocks_to_catalogue``;
	turning a checkbox off does not downgrade per-company catalogue rules.
	"""
	if _legacy_hard_block_enabled(rule):
		return True
	catalogue = get_rule_catalogue(company)
	row = catalogue.get(rule)
	if row is not None:
		return bool(row.enabled) and row.enforcement_mode == ENFORCEMENT_HARD_BLOCK
	if _catalogue_configured_for_company(company) or _any_suitability_rules_exist():
		return False
	return False


def apply_settings_hard_blocks_to_catalogue(settings) -> None:
	"""Promote catalogue rows to Hard Block when a global hard-block checkbox is on.

	Does not downgrade existing company rules when a checkbox is off; runtime
	checks still honour catalogue Hard Block rows and per-company configuration.
	"""
	if not frappe.db.table_exists("Bed Suitability Rule"):
		return
	fieldmap = {
		RULE_GENDER: "bed_suitability_hard_block_gender",
		RULE_ISOLATION: "bed_suitability_hard_block_isolation",
		RULE_CARE_LEVEL: "bed_suitability_hard_block_care_level",
	}
	updated = False
	for rule_type, fieldname in fieldmap.items():
		if not bool(int(settings.get(fieldname) or 0)):
			continue
		frappe.db.set_value(
			"Bed Suitability Rule",
			{"rule_type": rule_type, "enabled": 1},
			"enforcement_mode",
			ENFORCEMENT_HARD_BLOCK,
			update_modified=True,
		)
		updated = True
	if updated:
		clear_suitability_rule_cache()


def _allocation_company(inpatient_record, service_unit: str) -> str | None:
	company = getattr(inpatient_record, "company", None)
	if company:
		return company
	return frappe.db.get_value("Healthcare Service Unit", service_unit, "company")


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
	return frappe.db.get_value("Healthcare Service Unit Type", admission_type, "expected_bed_category")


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
	company = _allocation_company(inpatient_record, service_unit)

	gender_need = patient_gender_label(inpatient_record)
	bed_gender = bed.gender_suitability or "Any"
	if (
		_rule_is_enabled(RULE_GENDER, company)
		and bed_gender != "Any"
		and gender_need
		and bed_gender != gender_need
	):
		findings.append(
			SuitabilityFinding(
				rule=RULE_GENDER,
				message=_("Bed {0} is restricted to {1} patients; this patient is {2}.").format(
					frappe.bold(service_unit), bed_gender, gender_need
				),
				hard_block=_hard_block_enabled(RULE_GENDER, company),
			)
		)

	required_isolation = (getattr(inpatient_record, "required_isolation_level", None) or "None").strip()
	bed_isolation = (bed.isolation_level or "None").strip()
	need_rank = ISOLATION_RANK.get(required_isolation, 0)
	bed_rank = ISOLATION_RANK.get(bed_isolation, 0)
	if _rule_is_enabled(RULE_ISOLATION, company) and need_rank > bed_rank:
		findings.append(
			SuitabilityFinding(
				rule=RULE_ISOLATION,
				message=_(
					"Patient isolation precaution ({0}) exceeds bed isolation capability ({1}) for {2}."
				).format(required_isolation, bed_isolation, frappe.bold(service_unit)),
				hard_block=_hard_block_enabled(RULE_ISOLATION, company),
			)
		)

	expected_category = _expected_bed_category(inpatient_record)
	bed_category = bed.bed_category or "General"
	if _rule_is_enabled(RULE_CARE_LEVEL, company) and expected_category and bed_category != expected_category:
		findings.append(
			SuitabilityFinding(
				rule=RULE_CARE_LEVEL,
				message=_("Admission expects a {0} bed; {1} is categorised as {2}.").format(
					expected_category, frappe.bold(service_unit), bed_category
				),
				hard_block=_hard_block_enabled(RULE_CARE_LEVEL, company),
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
	findings: list[SuitabilityFinding] | None = None,
) -> list[SuitabilityFinding]:
	findings = findings if findings is not None else evaluate_bed_suitability(inpatient_record, service_unit)
	if not findings:
		return findings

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

	return findings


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
			"allocated_by": bed_change_actor(),
			"allocated_on": frappe.utils.now_datetime(),
		}
	).insert(ignore_permissions=True)


def _whitelist_docname(value, label: str) -> str:
	if not isinstance(value, str) or not value.strip():
		frappe.throw(_("Invalid {0}.").format(label))
	return value.strip()


@frappe.whitelist()
def preview_bed_suitability(inpatient_record: str, service_unit: str) -> list[dict]:
	inpatient_record = _whitelist_docname(inpatient_record, _("Inpatient Record"))
	service_unit = _whitelist_docname(service_unit, _("Service Unit"))
	frappe.has_permission("Inpatient Record", "read", inpatient_record, throw=True)
	frappe.has_permission("Healthcare Service Unit", "read", service_unit, throw=True)
	doc = frappe.get_doc("Inpatient Record", inpatient_record)
	return [asdict(finding) for finding in evaluate_bed_suitability(doc, service_unit)]
