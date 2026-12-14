# Copyright (c) 2025, Tacten and contributors

import frappe

from healthcare.healthcare.bed_management.bed_block import assert_bed_available_for_reservation, block_bed
from healthcare.healthcare.bed_management.bed_maintenance import (
	begin_maintenance_work,
	complete_maintenance_work,
	confirm_return_to_service,
	start_bed_maintenance,
)
from healthcare.healthcare.bed_management.operational_readiness import (
	MAINTENANCE,
	READY,
	VACANT,
	is_bed_in_open_allocatable_pool,
)
from healthcare.healthcare.doctype.healthcare_service_unit.test_healthcare_service_unit import create_beds
from healthcare.healthcare.doctype.inpatient_record.inpatient_record import admit_patient
from healthcare.healthcare.doctype.inpatient_record.test_inpatient_record import create_inpatient
from healthcare.tests.utils import HealthcareTestSuite


class TestBedMaintenance(HealthcareTestSuite):
	def setUp(self):
		super().setUp()
		if not frappe.db.exists("Role", "Maintenance User"):
			frappe.get_doc({"doctype": "Role", "role_name": "Maintenance User", "desk_access": 1}).insert(
				ignore_permissions=True
			)

	def _task_for_bed(self, bed_name: str) -> str:
		return frappe.db.get_value(
			"Bed Maintenance Task",
			{"service_unit": bed_name, "status": ["!=", "Completed"]},
			"name",
		)

	def test_maintenance_lifecycle_requires_return_to_service(self):
		bed = create_beds("_Test Maint Lifecycle")[0]
		bed.operational_readiness = READY
		bed.save()

		start_bed_maintenance(bed.name, "Broken bed motor")
		task_name = self._task_for_bed(bed.name)

		self.assertEqual(
			MAINTENANCE, frappe.db.get_value("Healthcare Service Unit", bed.name, "operational_readiness")
		)
		self.assertFalse(is_bed_in_open_allocatable_pool(bed.name))

		begin_maintenance_work(task_name)
		complete_maintenance_work(task_name)

		self.assertEqual(
			MAINTENANCE, frappe.db.get_value("Healthcare Service Unit", bed.name, "operational_readiness")
		)
		self.assertEqual(
			"Pending Return to Service",
			frappe.db.get_value("Bed Maintenance Task", task_name, "status"),
		)

		confirm_return_to_service(task_name)
		self.assertEqual(
			READY, frappe.db.get_value("Healthcare Service Unit", bed.name, "operational_readiness")
		)
		self.assertTrue(is_bed_in_open_allocatable_pool(bed.name))

		task = frappe.get_doc("Bed Maintenance Task", task_name)
		self.assertTrue(task.maintenance_completed_on)
		self.assertTrue(task.return_to_service_on)

	def test_reservation_rejects_maintenance_bed(self):
		bed = create_beds("_Test Maint Reserve")[0]
		start_bed_maintenance(bed.name, "Electrical work")
		with self.assertRaises(frappe.ValidationError):
			assert_bed_available_for_reservation(bed.name)

	def test_block_does_not_create_maintenance_task(self):
		bed = create_beds("_Test Block Not Maint")[0]
		block_bed(bed.name, "Admin hold")
		self.assertFalse(frappe.db.exists("Bed Maintenance Task", {"service_unit": bed.name}))

	def test_admit_rejects_maintenance_bed(self):
		bed = create_beds("_Test Maint Admit")[0]
		start_bed_maintenance(bed.name, "Fixture repair")
		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		with self.assertRaises(frappe.ValidationError):
			admit_patient(ip_record, bed.name, frappe.utils.now_datetime())
