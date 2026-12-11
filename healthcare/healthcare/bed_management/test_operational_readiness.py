# Copyright (c) 2025, Tacten and contributors

import frappe
from frappe.utils import now_datetime

from healthcare.healthcare.bed_management.operational_readiness import (
	CLEANING,
	HELD_FOR_RETURN,
	READY,
	RESERVED,
	VACANT,
	has_active_physical_occupancy,
	is_bed_in_open_allocatable_pool,
	is_operational_state_allocatable,
	validate_transition,
)
from healthcare.healthcare.doctype.healthcare_service_unit.test_healthcare_service_unit import create_beds
from healthcare.healthcare.doctype.inpatient_record.inpatient_record import admit_patient
from healthcare.healthcare.doctype.inpatient_record.test_inpatient_record import create_inpatient
from healthcare.tests.utils import HealthcareTestSuite


class TestBedOperationalReadiness(HealthcareTestSuite):
	def test_new_inpatient_bed_defaults_to_vacant_operational_readiness(self):
		bed = create_beds("_Test Op Bed Default")[0]
		self.assertEqual(bed.operational_readiness, VACANT)

	def test_allowed_transition_writes_history(self):
		bed = create_beds("_Test Op Bed History")[0]
		bed.operational_readiness = CLEANING
		bed.save()

		history = frappe.get_all(
			"Bed Operational Status History",
			filters={"service_unit": bed.name},
			pluck="to_state",
		)
		self.assertEqual(history, [CLEANING])

	def test_rejected_transition_raises(self):
		bed = create_beds("_Test Op Bed Reject")[0]
		bed.operational_readiness = CLEANING
		bed.save()

		bed.operational_readiness = RESERVED
		with self.assertRaises(frappe.ValidationError):
			bed.save()

	def test_reserved_and_held_for_return_never_in_allocatable_pool(self):
		bed = create_beds("_Test Protected Pool")[0]
		for state in (RESERVED, HELD_FOR_RETURN):
			bed.operational_readiness = state
			bed.save()
			self.assertFalse(is_bed_in_open_allocatable_pool(bed.name))
			bed.operational_readiness = VACANT
			bed.save()

	def test_allocatable_states_follow_healthcare_settings(self):
		frappe.db.set_single_value("Healthcare Settings", "bed_restrict_allocatable_to_vacant", 0)
		frappe.clear_cache(doctype="Healthcare Settings")
		self.assertTrue(is_operational_state_allocatable(READY))

		frappe.db.set_single_value("Healthcare Settings", "bed_restrict_allocatable_to_vacant", 1)
		frappe.clear_cache(doctype="Healthcare Settings")
		self.assertFalse(is_operational_state_allocatable(READY))
		self.assertTrue(is_operational_state_allocatable(VACANT))

	def test_physical_occupancy_blocks_allocatable_pool(self):
		bed = create_beds("_Test Phys Occ Pool")[0]
		self.assertTrue(is_bed_in_open_allocatable_pool(bed.name))

		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed.name, now_datetime())

		self.assertTrue(has_active_physical_occupancy(bed.name))
		self.assertFalse(is_bed_in_open_allocatable_pool(bed.name))

	def test_validate_transition_matrix_samples(self):
		validate_transition(VACANT, READY)
		validate_transition(READY, CLEANING)
		with self.assertRaises(frappe.ValidationError):
			validate_transition("Blocked", RESERVED)
