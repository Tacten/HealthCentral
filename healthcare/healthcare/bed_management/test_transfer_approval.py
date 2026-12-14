# Copyright (c) 2025, Tacten and contributors

import frappe
from frappe.utils import now_datetime

from healthcare.healthcare.api.bed_board import resolve_board_ward
from healthcare.healthcare.bed_management.operational_readiness import VACANT
from healthcare.healthcare.bed_management.transfer_approval import (
	STATUS_PENDING_APPROVAL,
	STATUS_REJECTED,
	approve_transfer_request,
	reject_transfer_request,
)
from healthcare.healthcare.doctype.healthcare_service_unit.test_healthcare_service_unit import create_beds
from healthcare.healthcare.doctype.inpatient_record.inpatient_record import admit_patient
from healthcare.healthcare.doctype.inpatient_record.test_inpatient_record import create_inpatient
from healthcare.tests.utils import HealthcareTestSuite


class TestTransferApproval(HealthcareTestSuite):
	def tearDown(self):
		self._reset_transfer_policy()

	def _reset_transfer_policy(self):
		settings = frappe.get_single("Healthcare Settings")
		settings.transfer_approval_mode = "Off"
		settings.require_transfer_arrival_confirmation = 0
		settings.require_transfer_reason = 0
		settings.set("transfer_approval_wards", [])
		settings.save(ignore_permissions=True)
		frappe.clear_cache(doctype="Healthcare Settings")

	def _enable_all_inter_ward_approval(self):
		settings = frappe.get_single("Healthcare Settings")
		settings.transfer_approval_mode = "All Inter-Ward"
		settings.require_transfer_arrival_confirmation = 0
		settings.save(ignore_permissions=True)
		frappe.clear_cache(doctype="Healthcare Settings")

	def test_transfer_off_path_keeps_immediate_occupancy_change(self):
		bed_a = create_beds("_Test Xfer Off A")[0]
		bed_b = create_beds("_Test Xfer Off B")[0]
		for bed in (bed_a, bed_b):
			bed.operational_readiness = VACANT
			bed.save(ignore_permissions=True)

		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed_a.name, now_datetime())
		ip_record.reload()

		ip_record.transfer(bed_b.name, now_datetime(), leave_from=bed_a.name)
		ip_record.reload()

		self.assertEqual(
			"Occupied", frappe.db.get_value("Healthcare Service Unit", bed_b.name, "occupancy_status")
		)
		self.assertFalse(
			frappe.db.exists(
				"Inpatient Transfer Request",
				{"inpatient_record": ip_record.name, "status": ["!=", "Completed"]},
			)
		)

	def test_rejected_approval_leaves_source_occupied(self):
		self._enable_all_inter_ward_approval()
		bed_a = create_beds("_Test Xfer Rej A")[0]
		bed_b = create_beds("_Test Xfer Rej B")[0]
		for bed in (bed_a, bed_b):
			bed.operational_readiness = VACANT
			bed.save(ignore_permissions=True)

		self.assertNotEqual(resolve_board_ward(bed_a.name), resolve_board_ward(bed_b.name))

		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed_a.name, now_datetime())
		ip_record.reload()

		result = ip_record.transfer(bed_b.name, now_datetime(), leave_from=bed_a.name)
		self.assertTrue(result and result.get("transfer_request"))

		request_name = result["transfer_request"]
		self.assertEqual(
			STATUS_PENDING_APPROVAL,
			frappe.db.get_value("Inpatient Transfer Request", request_name, "status"),
		)
		self.assertEqual(
			"Occupied", frappe.db.get_value("Healthcare Service Unit", bed_a.name, "occupancy_status")
		)

		reject_transfer_request(request_name, "Not accepted")
		self.assertEqual(
			STATUS_REJECTED,
			frappe.db.get_value("Inpatient Transfer Request", request_name, "status"),
		)
		self.assertEqual(
			"Occupied", frappe.db.get_value("Healthcare Service Unit", bed_a.name, "occupancy_status")
		)
		self.assertEqual(
			"Vacant", frappe.db.get_value("Healthcare Service Unit", bed_b.name, "occupancy_status")
		)

	def test_approved_transfer_completes_without_arrival_step(self):
		self._enable_all_inter_ward_approval()
		bed_a = create_beds("_Test Xfer Approve A")[0]
		bed_b = create_beds("_Test Xfer Approve B")[0]
		for bed in (bed_a, bed_b):
			bed.operational_readiness = VACANT
			bed.save(ignore_permissions=True)

		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed_a.name, now_datetime())
		ip_record.reload()

		result = ip_record.transfer(bed_b.name, now_datetime(), leave_from=bed_a.name)
		approve_transfer_request(result["transfer_request"])
		ip_record.reload()

		self.assertEqual(
			"Vacant", frappe.db.get_value("Healthcare Service Unit", bed_a.name, "occupancy_status")
		)
		self.assertEqual(
			"Occupied", frappe.db.get_value("Healthcare Service Unit", bed_b.name, "occupancy_status")
		)
		self.assertTrue(
			frappe.db.exists(
				"Inpatient Transfer History",
				{
					"inpatient_record": ip_record.name,
					"from_service_unit": bed_a.name,
					"to_service_unit": bed_b.name,
				},
			)
		)
