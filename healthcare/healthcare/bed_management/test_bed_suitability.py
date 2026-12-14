# Copyright (c) 2025, Tacten and contributors

import frappe

from healthcare.healthcare.bed_management.bed_suitability import (
	RULE_GENDER,
	BedSuitabilityWarning,
	enforce_bed_suitability,
	evaluate_bed_suitability,
	patient_gender_label,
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


class TestBedSuitability(HealthcareTestSuite):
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
		bed = create_beds("_Test Gender Hard")[0]
		bed.gender_suitability = "Male"
		bed.save(ignore_permissions=True)

		settings = frappe.get_single("Healthcare Settings")
		settings.bed_suitability_hard_block_gender = 1
		settings.save(ignore_permissions=True)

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

		settings.bed_suitability_hard_block_gender = 0
		settings.save(ignore_permissions=True)

	def test_transfer_warns_on_care_level_mismatch(self):
		beds = create_beds("_Test Care Suit", count=2)
		source, dest = beds[0], beds[1]
		source.bed_category = "General"
		source.save(ignore_permissions=True)
		dest.bed_category = "ICU"
		dest.save(ignore_permissions=True)

		ward_type_name = frappe.db.get_value(
			"Healthcare Service Unit Type",
			source.service_unit_type,
			"service_unit_type",
		)
		general_type = frappe.db.exists("Healthcare Service Unit Type", {"service_unit_type": ward_type_name})
		self.assertTrue(general_type)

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
