# Copyright (c) 2018, Frappe Technologies Pvt. Ltd. and Contributors
# See license.txt


from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from healthcare.healthcare.doctype.patient_appointment.test_patient_appointment import (
	create_appointment_type,
)
from healthcare.healthcare.doctype.patient_encounter.patient_encounter import (
	PatientEncounter,
	get_medications_query,
	get_permitted_patient,
)


class TestPatientEncounter(IntegrationTestCase):
	def setUp(self):
		try:
			gender_m = frappe.get_doc({"doctype": "Gender", "gender": "MALE"}).insert()
			gender_f = frappe.get_doc({"doctype": "Gender", "gender": "FEMALE"}).insert()
		except frappe.exceptions.DuplicateEntryError:
			gender_m = frappe.get_doc({"doctype": "Gender", "gender": "MALE"})
			gender_f = frappe.get_doc({"doctype": "Gender", "gender": "FEMALE"})

		self.patient_male = frappe.get_doc(
			{
				"doctype": "Patient",
				"first_name": "John",
				"sex": gender_m.gender,
			}
		).insert()
		self.patient_female = frappe.get_doc(
			{
				"doctype": "Patient",
				"first_name": "Curie",
				"sex": gender_f.gender,
			}
		).insert()
		self.practitioner = frappe.get_doc(
			{
				"doctype": "Healthcare Practitioner",
				"first_name": "Doc",
				"sex": "MALE",
			}
		).insert()
		try:
			self.care_plan_male = frappe.get_doc(
				{
					"doctype": "Treatment Plan Template",
					"template_name": "test plan - m",
					"gender": gender_m.gender,
				}
			).insert()
			self.care_plan_female = frappe.get_doc(
				{
					"doctype": "Treatment Plan Template",
					"template_name": "test plan - f",
					"gender": gender_f.gender,
				}
			).insert()
		except frappe.exceptions.DuplicateEntryError:
			self.care_plan_male = frappe.get_doc(
				{
					"doctype": "Treatment Plan Template",
					"template_name": "test plan - m",
					"gender": gender_m.gender,
				}
			)
			self.care_plan_female = frappe.get_doc(
				{
					"doctype": "Treatment Plan Template",
					"template_name": "test plan - f",
					"gender": gender_f.gender,
				}
			)

	def test_validate_insurance_policy_when_field_missing_from_meta(self):
		encounter = frappe.get_doc(
			{
				"doctype": "Patient Encounter",
				"patient": self.patient_male.name,
				"practitioner": self.practitioner.name,
				"appointment_type": create_appointment_type().name,
			}
		)
		encounter.insert()

		original_has_field = encounter.meta.has_field

		def has_field_without_insurance(fieldname):
			if fieldname == "insurance_policy":
				return False
			return original_has_field(fieldname)

		with patch.object(encounter.meta, "has_field", has_field_without_insurance):
			encounter.validate_insurance_policy()
			encounter.save()

	def test_patient_change_clears_insurance_policy(self):
		from healthcare.healthcare.doctype.patient_insurance_policy.test_patient_insurance_policy import (
			get_new_insurance_policy,
		)

		policy = get_new_insurance_policy(self.patient_male.name)
		policy.submit()

		encounter = frappe.get_doc(
			{
				"doctype": "Patient Encounter",
				"patient": self.patient_male.name,
				"practitioner": self.practitioner.name,
				"appointment_type": create_appointment_type().name,
				"insurance_policy": policy.name,
			}
		)
		encounter.insert()

		encounter = frappe.get_doc("Patient Encounter", encounter.name)
		encounter.patient = self.patient_female.name
		encounter.save()
		self.assertFalse(encounter.insurance_policy)
		self.assertFalse(encounter.insurance_coverage)

	def test_patient_change_keeps_replacement_insurance_policy(self):
		from healthcare.healthcare.doctype.patient_insurance_policy.test_patient_insurance_policy import (
			get_new_insurance_policy,
		)

		policy_male = get_new_insurance_policy(self.patient_male.name)
		policy_male.submit()
		policy_female = get_new_insurance_policy(self.patient_female.name)
		policy_female.submit()

		encounter = frappe.get_doc(
			{
				"doctype": "Patient Encounter",
				"patient": self.patient_male.name,
				"practitioner": self.practitioner.name,
				"appointment_type": create_appointment_type().name,
				"insurance_policy": policy_male.name,
			}
		)
		encounter.insert()

		encounter = frappe.get_doc("Patient Encounter", encounter.name)
		encounter.patient = self.patient_female.name
		encounter.insurance_policy = policy_female.name
		encounter.save()
		self.assertEqual(encounter.insurance_policy, policy_female.name)

	def test_patient_change_rejects_explicit_wrong_policy(self):
		from healthcare.healthcare.doctype.patient_insurance_policy.test_patient_insurance_policy import (
			get_new_insurance_policy,
		)

		policy_male = get_new_insurance_policy(self.patient_male.name)
		policy_male.submit()

		encounter = frappe.get_doc(
			{
				"doctype": "Patient Encounter",
				"patient": self.patient_male.name,
				"practitioner": self.practitioner.name,
				"appointment_type": create_appointment_type().name,
			}
		)
		encounter.insert()

		encounter = frappe.get_doc("Patient Encounter", encounter.name)
		encounter.patient = self.patient_female.name
		encounter.insurance_policy = policy_male.name
		self.assertRaises(frappe.ValidationError, encounter.save)

	def test_insurance_policy_must_belong_to_patient(self):
		from healthcare.healthcare.doctype.patient_insurance_policy.test_patient_insurance_policy import (
			get_new_insurance_policy,
		)

		policy = get_new_insurance_policy(self.patient_male.name)
		policy.submit()

		encounter = frappe.get_doc(
			{
				"doctype": "Patient Encounter",
				"patient": self.patient_female.name,
				"practitioner": self.practitioner.name,
				"appointment_type": create_appointment_type().name,
				"insurance_policy": policy.name,
			}
		)
		self.assertRaises(frappe.ValidationError, encounter.insert)

	def test_treatment_plan_template_filter(self):
		encounter = frappe.get_doc(
			{
				"doctype": "Patient Encounter",
				"patient": self.patient_male.name,
				"practitioner": self.practitioner.name,
				"appointment_type": create_appointment_type().name,
			}
		).insert()
		plans = PatientEncounter.get_applicable_treatment_plans(encounter.as_dict())
		self.assertEqual(plans[0]["name"], self.care_plan_male.template_name)

		encounter = frappe.get_doc(
			{
				"doctype": "Patient Encounter",
				"patient": self.patient_female.name,
				"practitioner": self.practitioner.name,
				"appointment_type": create_appointment_type().name,
			}
		).insert()
		plans = PatientEncounter.get_applicable_treatment_plans(encounter.as_dict())
		self.assertEqual(plans[0]["name"], self.care_plan_female.template_name)

	def test_get_medications_query(self):
		medication = frappe.db.get_value("Medication", {"generic_name": "Paracetamol"})
		if not medication:
			self.skipTest("Paracetamol medication fixture not found")
		item = frappe.db.get_value("Medication Linked Item", {"parent": medication}, "item")

		results = get_medications_query("Item", None, "name", 0, 20, {"medication": medication})
		self.assertIn(item, [row[0] for row in results])

	def test_get_medications_query_filters_by_search_text(self):
		medication = frappe.db.get_value("Medication", {"generic_name": "Paracetamol"})
		if not medication:
			self.skipTest("Paracetamol medication fixture not found")
		filters = {"medication": medication}

		self.assertTrue(get_medications_query("Item", "Paracetamol", "name", 0, 20, filters))
		self.assertFalse(get_medications_query("Item", "no such item", "name", 0, 20, filters))

	def test_get_medications_query_shows_stock_in_company_warehouse(self):
		medication = frappe.db.get_value("Medication", {"generic_name": "Paracetamol"})
		if not medication:
			self.skipTest("Paracetamol medication fixture not found")
		company = frappe.db.get_value("Company", {}, "name")
		warehouse = frappe.get_cached_value("Company", company, "default_warehouse")
		if not warehouse:
			self.skipTest("No default warehouse set on company")

		results = get_medications_query(
			"Item", None, "name", 0, 20, {"medication": medication, "company": company}
		)
		self.assertTrue(any("Actual Qty" in str(column) for column in results[0]))


class TestAllergyAnnotationPermission(HealthcareTestSuite):
	"""The drug search takes the patient from its filters, so it must not annotate one the
	caller has no right to read"""

	def test_a_readable_patient_is_annotated(self):
		self.assertEqual(get_permitted_patient({"patient": "_Test Patient"}), "_Test Patient")

	def test_a_patient_the_caller_cannot_read_is_not_annotated(self):
		frappe.set_user("Guest")
		try:
			self.assertIsNone(get_permitted_patient({"patient": "_Test Patient"}))
		finally:
			frappe.set_user("Administrator")

	def test_no_patient_filter_annotates_nothing(self):
		self.assertIsNone(get_permitted_patient({}))
