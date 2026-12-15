# Copyright (c) 2025, Tacten and contributors

import frappe

from healthcare.healthcare.bed_management.bed_suitability import (
	ENFORCEMENT_HARD_BLOCK,
	ENFORCEMENT_WARN,
	RULE_GENDER,
	RULE_ISOLATION,
	BedSuitabilityWarning,
	_hard_block_enabled,
	clear_suitability_rule_cache,
	enforce_bed_suitability,
	evaluate_bed_suitability,
	patient_gender_label,
	seed_default_suitability_rules,
)
from healthcare.healthcare.doctype.healthcare_service_unit.test_healthcare_service_unit import create_beds
from healthcare.healthcare.doctype.inpatient_record.inpatient_record import admit_patient, transfer_patient
from healthcare.healthcare.doctype.inpatient_record.test_inpatient_record import create_inpatient
from healthcare.tests.utils import HealthcareTestSuite


def _patient_not_matching_gender(bed_gender: str) -> str:
	for patient_name in frappe.get_all("Patient", pluck="name"):
		ip = frappe.get_doc({"doctype": "Inpatient Record", "patient": patient_name})
		label = patient_gender_label(ip)
		if label and label != bed_gender:
			return patient_name
	raise AssertionError("No patient with opposite gender in test data")


def _company() -> str:
	return frappe.defaults.get_global_default("company")


def _ensure_catalogue(**hard_by_rule: bool) -> None:
	company = _company()
	frappe.db.delete("Bed Suitability Rule", {"company": company})
	clear_suitability_rule_cache()
	seed_default_suitability_rules(company, hard_by_rule=hard_by_rule)


def _set_rule_enforcement(rule_type: str, enforcement_mode: str, *, enabled: int = 1) -> None:
	company = _company()
	name = frappe.db.get_value("Bed Suitability Rule", {"company": company, "rule_type": rule_type}, "name")
	if not name:
		_ensure_catalogue()
		name = frappe.db.get_value(
			"Bed Suitability Rule", {"company": company, "rule_type": rule_type}, "name"
		)
	doc = frappe.get_doc("Bed Suitability Rule", name)
	doc.enabled = enabled
	doc.enforcement_mode = enforcement_mode
	doc.save(ignore_permissions=True)
	clear_suitability_rule_cache()


class TestBedSuitability(HealthcareTestSuite):
	def setUp(self):
		super().setUp()
		_ensure_catalogue()

	def test_gender_mismatch_warns_without_override(self):
		bed = create_beds("_Test Gender Suit")[0]
		bed.gender_suitability = "Male"
		bed.save(ignore_permissions=True)

		ip_record = create_inpatient(_patient_not_matching_gender("Male"))
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)

		with self.assertRaises(BedSuitabilityWarning):
			admit_patient(ip_record, bed.name, frappe.utils.now_datetime())

	def test_gender_mismatch_override_records_audit(self):
		bed = create_beds("_Test Gender Override")[0]
		bed.gender_suitability = "Female"
		bed.save(ignore_permissions=True)

		ip_record = create_inpatient(_patient_not_matching_gender("Female"))
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)

		frappe.set_user("Administrator")
		admit_patient(
			ip_record,
			bed.name,
			frappe.utils.now_datetime(),
			suitability_override_reason="Clinical placement approved",
		)

		audit = frappe.get_all(
			"Bed Allocation Audit",
			filters={"inpatient_record": ip_record.name, "service_unit": bed.name},
			fields=["suitability_override", "override_reason", "action"],
		)
		self.assertEqual(len(audit), 1)
		self.assertTrue(audit[0].suitability_override)
		self.assertEqual(audit[0].override_reason, "Clinical placement approved")
		self.assertEqual(audit[0].action, "Admit")

	def test_hard_block_gender_prevents_override(self):
		_set_rule_enforcement(RULE_GENDER, ENFORCEMENT_HARD_BLOCK)

		bed = create_beds("_Test Gender Hard")[0]
		bed.gender_suitability = "Male"
		bed.save(ignore_permissions=True)

		ip_record = create_inpatient(_patient_not_matching_gender("Male"))
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)

		with self.assertRaises(frappe.ValidationError) as err:
			admit_patient(
				ip_record,
				bed.name,
				frappe.utils.now_datetime(),
				suitability_override_reason="Should not apply",
			)
		self.assertEqual(err.exception.__class__, frappe.ValidationError)
		self.assertNotEqual(err.exception.__class__, BedSuitabilityWarning)

	def test_disabled_gender_rule_skips_check(self):
		_set_rule_enforcement(RULE_GENDER, ENFORCEMENT_WARN, enabled=0)

		bed = create_beds("_Test Gender Disabled Rule")[0]
		bed.gender_suitability = "Male"
		bed.save(ignore_permissions=True)
		ip_record = create_inpatient(_patient_not_matching_gender("Male"))
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)

		self.assertFalse(evaluate_bed_suitability(ip_record, bed.name))
		admit_patient(ip_record, bed.name, frappe.utils.now_datetime())

	def test_transfer_warns_on_care_level_mismatch(self):
		beds = create_beds("_Test Care Suit", count=2)
		source, dest = beds[0], beds[1]
		source.bed_category = "General"
		source.save(ignore_permissions=True)
		dest.bed_category = "ICU"
		dest.save(ignore_permissions=True)

		general_type = source.service_unit_type
		frappe.db.set_value("Healthcare Service Unit Type", general_type, "expected_bed_category", "General")

		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.admission_service_unit_type = general_type
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)

		admit_patient(ip_record, source.name, frappe.utils.now_datetime())
		ip_record.reload()

		self.assertTrue(any(f.rule == "care_level" for f in evaluate_bed_suitability(ip_record, dest.name)))

		with self.assertRaises(BedSuitabilityWarning):
			transfer_patient(ip_record, dest.name, frappe.utils.now_datetime())

		transfer_patient(
			ip_record,
			dest.name,
			frappe.utils.now_datetime(),
			suitability_override_reason="ICU bed clinically indicated",
		)
		audits = frappe.get_all(
			"Bed Allocation Audit",
			filters={"inpatient_record": ip_record.name, "action": "Transfer"},
			pluck="suitability_override",
		)
		self.assertTrue(audits[-1])

	def test_evaluate_returns_gender_finding(self):
		bed = create_beds("_Test Eval Gender")[0]
		bed.gender_suitability = "Male"
		bed.save(ignore_permissions=True)
		ip_record = create_inpatient(_patient_not_matching_gender("Male"))
		findings = evaluate_bed_suitability(ip_record, bed.name)
		self.assertTrue(any(f.rule == RULE_GENDER for f in findings))
		with self.assertRaises(BedSuitabilityWarning):
			enforce_bed_suitability(ip_record, bed.name, action="Admit")

	def test_deleted_rule_type_still_evaluates_as_warn(self):
		"""Deleting a catalogue row must not silently disable that check."""
		company = _company()
		name = frappe.db.get_value(
			"Bed Suitability Rule", {"company": company, "rule_type": RULE_ISOLATION}, "name"
		)
		frappe.delete_doc("Bed Suitability Rule", name, force=True, ignore_permissions=True)
		clear_suitability_rule_cache()

		bed = create_beds("_Test Isolation Partial")[0]
		bed.isolation_level = "None"
		bed.save(ignore_permissions=True)

		ip_record = create_inpatient(frappe.get_all("Patient", pluck="name")[0])
		ip_record.required_isolation_level = "Airborne"
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)

		findings = evaluate_bed_suitability(ip_record, bed.name)
		isolation = next(f for f in findings if f.rule == RULE_ISOLATION)
		self.assertFalse(isolation.hard_block)
		with self.assertRaises(BedSuitabilityWarning):
			enforce_bed_suitability(ip_record, bed.name, action="Admit", findings=findings)

	def test_hard_block_is_company_scoped(self):
		company_a = _company()
		_set_rule_enforcement(RULE_GENDER, ENFORCEMENT_HARD_BLOCK)

		company_b_name = "_Test Suitability Co B"
		if not frappe.db.exists("Company", company_b_name):
			frappe.get_doc(
				{
					"doctype": "Company",
					"company_name": company_b_name,
					"abbr": "TSB",
					"default_currency": "INR",
					"country": "India",
				}
			).insert(ignore_permissions=True)

		frappe.db.delete("Bed Suitability Rule", {"company": company_b_name})
		clear_suitability_rule_cache()
		seed_default_suitability_rules(company_b_name, hard_by_rule={RULE_GENDER: False})

		self.assertTrue(_hard_block_enabled(RULE_GENDER, company_a))
		self.assertFalse(_hard_block_enabled(RULE_GENDER, company_b_name))
