# Copyright (c) 2025, Tacten and contributors

import json

import frappe
from frappe.utils import now_datetime

from healthcare.healthcare.bed_management.bed_fhir import (
	EXTENSION_OPERATIONAL_READINESS,
	SYSTEM_BED_TASK_TYPE,
	SYSTEM_V2_0116,
	bed_location_to_fhir,
	bed_task_to_fhir,
	export_encounter_locations_fhir,
	export_fixture_bundle,
	export_location_fhir,
	operational_readiness_from_fhir_location,
	operational_readiness_to_fhir_codings,
)
from healthcare.healthcare.bed_management.operational_readiness import (
	CLEANING,
	HELD_FOR_RETURN,
	MAINTENANCE,
	OPERATIONAL_STATES,
	READY,
	RESERVED,
	VACANT,
)
from healthcare.healthcare.doctype.healthcare_service_unit.test_healthcare_service_unit import create_beds
from healthcare.healthcare.doctype.inpatient_record.inpatient_record import admit_patient
from healthcare.healthcare.doctype.inpatient_record.test_inpatient_record import create_inpatient
from healthcare.tests.utils import HealthcareTestSuite


class TestBedFhirMapping(HealthcareTestSuite):
	def test_all_operational_states_round_trip(self):
		for state in OPERATIONAL_STATES:
			operational_status, extensions = operational_readiness_to_fhir_codings(state)
			location = {
				"resourceType": "Location",
				"operationalStatus": operational_status,
			}
			if extensions:
				location["extension"] = extensions
			self.assertEqual(state, operational_readiness_from_fhir_location(location))

	def test_fixture_bundle_valid_fhir_json(self):
		bundle = export_fixture_bundle()
		for key in ("location", "encounter", "task"):
			self.assertIn(key, bundle)
			serialized = json.dumps(bundle[key])
			parsed = json.loads(serialized)
			self.assertEqual(bundle[key], parsed)
		self.assertEqual("Location", bundle["location"]["resourceType"])
		self.assertEqual("Encounter", bundle["encounter"]["resourceType"])
		self.assertEqual("Task", bundle["task"]["resourceType"])

	def test_fixture_location_ready_uses_extension(self):
		location = export_fixture_bundle()["location"]
		ext_codes = [
			e["valueCode"]
			for e in location.get("extension", [])
			if e.get("url") == EXTENSION_OPERATIONAL_READINESS
		]
		self.assertEqual(["ready-for-allocation"], ext_codes)
		coding = location["operationalStatus"]["coding"][0]
		self.assertEqual(SYSTEM_V2_0116, coding["system"])
		self.assertEqual("U", coding["code"])

	def test_fixture_encounter_location_period(self):
		loc_entry = export_fixture_bundle()["encounter"]["location"][0]
		self.assertIn("period", loc_entry)
		self.assertEqual("2026-01-01T10:00:00", loc_entry["period"]["start"])
		self.assertNotIn("end", loc_entry["period"])

	def test_fixture_task_links_location_and_encounter(self):
		task = export_fixture_bundle()["task"]
		self.assertEqual("cleaning", task["code"]["coding"][0]["code"])
		self.assertEqual(SYSTEM_BED_TASK_TYPE, task["code"]["coding"][0]["system"])
		self.assertTrue(task["focus"]["reference"].startswith("Location/"))
		self.assertTrue(task["for"]["reference"].startswith("Encounter/"))

	def test_export_location_from_hsu_doc(self):
		bed = create_beds("_Test FHIR Loc")[0]
		bed.operational_readiness = RESERVED
		bed.save()
		payload = export_location_fhir(bed.name)
		self.assertEqual("Location", payload["resourceType"])
		self.assertEqual(RESERVED, operational_readiness_from_fhir_location(payload))

	def test_export_encounter_locations_from_admission(self):
		bed = create_beds("_Test FHIR Enc")[0]
		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed.name, now_datetime())
		encounter = export_encounter_locations_fhir(ip_record.name)
		self.assertEqual("Encounter", encounter["resourceType"])
		self.assertEqual(1, len(encounter["location"]))
		self.assertIn("period", encounter["location"][0])

	def test_bed_task_to_fhir_maintenance(self):
		task = bed_task_to_fhir(task_kind="maintenance", bed_service_unit="BED-1", task_id="t1")
		self.assertEqual("Task", task["resourceType"])
		self.assertEqual("maintenance", task["code"]["coding"][0]["code"])

	def test_custom_states_use_extension_not_only_v2_0116(self):
		for state in (READY, RESERVED, HELD_FOR_RETURN):
			_, extensions = operational_readiness_to_fhir_codings(state)
			self.assertTrue(extensions)
			self.assertEqual(
				EXTENSION_OPERATIONAL_READINESS,
				extensions[0]["url"],
			)

	def test_vacant_and_cleaning_have_no_extension(self):
		for state in (VACANT, CLEANING):
			_, extensions = operational_readiness_to_fhir_codings(state)
			self.assertFalse(extensions)

	def test_bed_location_to_fhir_from_dict_like_doc(self):
		class _Doc:
			name = "Ward-A/Bed-1"
			healthcare_service_unit_name = "Bed 1"
			inpatient_occupancy = 1
			is_group = 0
			parent_healthcare_service_unit = "Ward-A"
			operational_readiness = MAINTENANCE

		payload = bed_location_to_fhir(_Doc())
		self.assertEqual(MAINTENANCE, operational_readiness_from_fhir_location(payload))
		self.assertEqual("maintenance", payload["extension"][0]["valueCode"])
