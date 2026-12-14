# Copyright (c) 2025, Tacten and contributors

import frappe
from frappe.utils import now_datetime

from healthcare.healthcare.bed_management.operational_readiness import (
	BLOCKED,
	CLEANING,
	HELD_FOR_RETURN,
	READY,
	RESERVED,
	VACANT,
	has_active_physical_occupancy,
	is_bed_in_open_allocatable_pool,
	is_operational_state_allocatable,
	transition_operational_readiness,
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

	def test_cannot_mark_vacant_while_patient_physically_present(self):
		bed = create_beds("_Test Vacant While Occ")[0]
		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed.name, now_datetime())

		bed.reload()
		bed.operational_readiness = CLEANING
		bed.save()

		bed.operational_readiness = VACANT
		with self.assertRaises(frappe.ValidationError):
			bed.save()

	def test_non_inpatient_service_unit_not_in_allocatable_pool(self):
		bed = create_beds("_Test Non IP Pool")[0]
		frappe.db.set_value(
			"Healthcare Service Unit", bed.name, "inpatient_occupancy", 0, update_modified=False
		)
		frappe.clear_cache(doctype="Healthcare Service Unit")
		self.assertFalse(is_bed_in_open_allocatable_pool(bed.name))

	def test_blocking_requires_reason_on_form_save(self):
		bed = create_beds("_Test Block Reason")[0]
		bed.operational_readiness = BLOCKED
		with self.assertRaises(frappe.ValidationError):
			bed.save()

		bed.operational_readiness_change_reason = "Infection control hold"
		bed.save()

		bed.operational_readiness = VACANT
		with self.assertRaises(frappe.ValidationError):
			bed.save()

		bed.operational_readiness_change_reason = "Hold lifted"
		bed.save()

	def test_non_admin_cannot_edit_operational_readiness(self):
		bed = create_beds("_Test Op Perm")[0]
		user = frappe.db.exists("User", "test_physician_op_readiness@example.com")
		if not user:
			user = frappe.get_doc(
				{
					"doctype": "User",
					"email": "test_physician_op_readiness@example.com",
					"first_name": "Test",
					"send_welcome_email": 0,
					"roles": [{"role": "Physician"}],
				}
			).insert(ignore_permissions=True)
		else:
			user = frappe.get_doc("User", user)

		self.addCleanup(frappe.set_user, "Administrator")
		frappe.set_user(user.name)

		bed.reload()
		bed.operational_readiness = CLEANING
		with self.assertRaises(frappe.PermissionError):
			bed.save()

		frappe.set_user("Administrator")

	def test_transition_operational_readiness_whitelist(self):
		bed = create_beds("_Test Whitelist Op")[0]
		transition_operational_readiness(bed.name, CLEANING)
		self.assertEqual(
			frappe.db.get_value("Healthcare Service Unit", bed.name, "operational_readiness"), CLEANING
		)

	def test_operational_readiness_change_preserves_occupied_status(self):
		bed = create_beds("_Test Op Keeps Occ")[0]
		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed.name, now_datetime())
		self.assertEqual(
			"Occupied", frappe.db.get_value("Healthcare Service Unit", bed.name, "occupancy_status")
		)

		transition_operational_readiness(bed.name, CLEANING)
		self.assertEqual(
			"Occupied", frappe.db.get_value("Healthcare Service Unit", bed.name, "occupancy_status")
		)
