# Copyright (c) 2025, Tacten and contributors

import json
from datetime import datetime
from zoneinfo import ZoneInfo

import frappe
from frappe.utils import get_system_timezone, now_datetime

from healthcare.healthcare.bed_management.bed_fhir import (
	EXTENSION_OPERATIONAL_READINESS,
	SYSTEM_BED_TASK_TYPE,
	SYSTEM_V2_0116,
	bed_location_to_fhir,
	bed_task_to_fhir,
	export_encounter_locations_fhir,
	export_fixture_bundle,
	export_location_fhir,
	fhir_logical_id,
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
from healthcare.healthcare.doctype.inpatient_record.inpatient_record import (
	admit_patient,
	discharge_patient,
)
from healthcare.healthcare.doctype.inpatient_record.test_inpatient_record import create_inpatient
from healthcare.healthcare.doctype.patient_appointment.test_patient_appointment import create_patient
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
		op = location["operationalStatus"]
		self.assertEqual(SYSTEM_V2_0116, op["system"])
		self.assertEqual("U", op["code"])

	def test_fixture_encounter_location_period(self):
		loc_entry = export_fixture_bundle()["encounter"]["location"][0]
		self.assertIn("period", loc_entry)
		start = datetime.fromisoformat(loc_entry["period"]["start"])
		self.assertIsNotNone(start.tzinfo)
		self.assertEqual(
			datetime(2026, 1, 1, 10, 0, tzinfo=ZoneInfo(get_system_timezone())),
			start,
		)
		self.assertNotIn("end", loc_entry["period"])

	def test_fixture_task_links_location_and_encounter(self):
		bundle = export_fixture_bundle()
		task = bundle["task"]
		location_id = bundle["location"]["id"]
		self.assertEqual("cleaning", task["code"]["coding"][0]["code"])
		self.assertEqual(SYSTEM_BED_TASK_TYPE, task["code"]["coding"][0]["system"])
		self.assertEqual(f"Location/{location_id}", task["focus"]["reference"])
		self.assertTrue(task["encounter"]["reference"].startswith("Encounter/"))

	def test_export_location_from_hsu_doc(self):
		bed = create_beds("_Test FHIR Loc")[0]
		bed.operational_readiness = RESERVED
		bed.save()
		payload = export_location_fhir(bed.name)
		self.assertEqual("Location", payload["resourceType"])
		self.assertEqual(RESERVED, operational_readiness_from_fhir_location(payload))

	def test_export_encounter_locations_from_admission(self):
		bed = create_beds("_Test FHIR Enc")[0]
		patient = create_patient(patient_name="_Test FHIR Enc Patient")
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
		doc = frappe._dict(
			name="Ward-A/Bed-1",
			healthcare_service_unit_name="Bed 1",
			inpatient_occupancy=1,
			is_group=0,
			parent_healthcare_service_unit="Ward-A",
			operational_readiness=MAINTENANCE,
		)
		payload = bed_location_to_fhir(doc)
		self.assertEqual(MAINTENANCE, operational_readiness_from_fhir_location(payload))
		self.assertEqual("maintenance", payload["extension"][0]["valueCode"])

	def test_fhir_logical_id_avoids_scrub_collisions(self):
		self.assertNotEqual(fhir_logical_id("Bed 1"), fhir_logical_id("Bed-1"))

	def test_group_root_physical_type_is_site(self):
		doc = frappe._dict(
			name="All Units",
			healthcare_service_unit_name="Hospital",
			inpatient_occupancy=0,
			is_group=1,
			parent_healthcare_service_unit=None,
			operational_readiness=VACANT,
		)
		payload = bed_location_to_fhir(doc)
		self.assertEqual("si", payload["physicalType"]["coding"][0]["code"])

	def test_export_encounter_status_reflects_discharged_record(self):
		frappe.db.set_single_value("Healthcare Settings", "allow_discharge_despite_unbilled_services", 1)
		bed = create_beds("_Test FHIR Disc")[0]
		patient = create_patient(patient_name="_Test FHIR Disc Patient")
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed.name, now_datetime())
		ip_record.reload()
		discharge_patient(ip_record)
		encounter = export_encounter_locations_fhir(ip_record.name)
		self.assertEqual("finished", encounter["status"])

	def test_operational_status_round_trip_from_legacy_codeable_concept(self):
		_, extensions = operational_readiness_to_fhir_codings(CLEANING)
		location = {
			"resourceType": "Location",
			"operationalStatus": {
				"coding": [{"system": SYSTEM_V2_0116, "code": "H", "display": "Housekeeping"}]
			},
		}
		if extensions:
			location["extension"] = extensions
		self.assertEqual(CLEANING, operational_readiness_from_fhir_location(location))
