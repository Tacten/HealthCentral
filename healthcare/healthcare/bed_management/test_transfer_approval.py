# Copyright (c) 2025, Tacten and contributors

import frappe
from frappe.permissions import add_user_permission
from frappe.utils import now_datetime

from healthcare.healthcare.api.bed_board import resolve_board_ward
from healthcare.healthcare.bed_management.operational_readiness import VACANT
from healthcare.healthcare.bed_management.transfer_approval import (
	STATUS_CANCELLED,
	STATUS_PENDING_APPROVAL,
	STATUS_PENDING_ARRIVAL,
	STATUS_REJECTED,
	approve_transfer_request,
	cancel_transfer_request,
	confirm_transfer_arrival,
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

	def _enable_arrival_confirmation_only(self):
		settings = frappe.get_single("Healthcare Settings")
		settings.transfer_approval_mode = "Off"
		settings.require_transfer_arrival_confirmation = 1
		settings.save(ignore_permissions=True)
		frappe.clear_cache(doctype="Healthcare Settings")

	def _create_ot_bed(self, ward_name: str):
		ot_type = frappe.get_doc(
			{
				"doctype": "Healthcare Service Unit Type",
				"service_unit_type": f"_Test OT {ward_name}",
				"inpatient_occupancy": 1,
				"is_ot": 1,
				"allow_appointments": 0,
			}
		).insert(ignore_permissions=True)
		bed = create_beds(ward_name, count=1, service_unit_type=ot_type.name)[0]
		bed.operational_readiness = VACANT
		bed.save(ignore_permissions=True)
		return bed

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

	def test_procedure_transfer_completion_releases_held_ward_bed(self):
		self._enable_all_inter_ward_approval()
		frappe.db.set_single_value("Healthcare Settings", "require_transfer_arrival_confirmation", 1)
		frappe.clear_cache(doctype="Healthcare Settings")

		ward_bed = create_beds("_Test Xfer Hold Ward")[0]
		dest_bed = create_beds("_Test Xfer Hold Dest")[0]
		procedure_bed = self._create_ot_bed("_Test Xfer Hold OT")
		for bed in (ward_bed, dest_bed, procedure_bed):
			bed.operational_readiness = VACANT
			bed.save(ignore_permissions=True)

		self.assertNotEqual(resolve_board_ward(ward_bed.name), resolve_board_ward(dest_bed.name))

		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, ward_bed.name, now_datetime())
		ip_record.reload()

		ip_record.transfer(procedure_bed.name, now_datetime(), txred=1)
		ip_record.reload()
		self.assertEqual(
			"Occupied", frappe.db.get_value("Healthcare Service Unit", ward_bed.name, "occupancy_status")
		)

		result = ip_record.transfer(dest_bed.name, now_datetime(), leave_from=procedure_bed.name)
		request_name = result["transfer_request"]
		approve_transfer_request(request_name)
		confirm_transfer_arrival(request_name)
		ip_record.reload()

		self.assertEqual(
			"Vacant", frappe.db.get_value("Healthcare Service Unit", ward_bed.name, "occupancy_status")
		)
		self.assertEqual(
			"Vacant", frappe.db.get_value("Healthcare Service Unit", procedure_bed.name, "occupancy_status")
		)
		self.assertEqual(
			"Occupied", frappe.db.get_value("Healthcare Service Unit", dest_bed.name, "occupancy_status")
		)

	def test_cancel_pending_arrival_closes_request(self):
		self._enable_arrival_confirmation_only()
		bed_a = create_beds("_Test Xfer Cancel A")[0]
		bed_b = create_beds("_Test Xfer Cancel B")[0]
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
		request_name = result["transfer_request"]
		self.assertEqual(
			STATUS_PENDING_ARRIVAL,
			frappe.db.get_value("Inpatient Transfer Request", request_name, "status"),
		)

		cancel_transfer_request(request_name, "Patient already moved")
		self.assertEqual(
			STATUS_CANCELLED,
			frappe.db.get_value("Inpatient Transfer Request", request_name, "status"),
		)
		self.assertEqual(
			"Occupied", frappe.db.get_value("Healthcare Service Unit", bed_a.name, "occupancy_status")
		)

	def _pending_approval_transfer(self):
		self._enable_all_inter_ward_approval()
		bed_a = create_beds("_Test Xfer Pending Appr A")[0]
		bed_b = create_beds("_Test Xfer Pending Appr B")[0]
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
		request_name = result["transfer_request"]
		self.assertEqual(
			STATUS_PENDING_APPROVAL,
			frappe.db.get_value("Inpatient Transfer Request", request_name, "status"),
		)
		return bed_a, bed_b, request_name

	def test_pending_approval_cancel_by_source_ward(self):
		bed_a, _bed_b, request_name = self._pending_approval_transfer()
		nurse = "_test_xfer_cancel_src_appr@example.com"
		self._assign_nurse_to_ward(nurse, resolve_board_ward(bed_a.name))
		frappe.set_user(nurse)
		try:
			cancel_transfer_request(request_name, "Cancelled at source")
		finally:
			frappe.set_user("Administrator")
			frappe.db.delete("User Permission", {"user": nurse})
		self.assertEqual(
			STATUS_CANCELLED,
			frappe.db.get_value("Inpatient Transfer Request", request_name, "status"),
		)

	def test_pending_approval_cancel_by_destination_ward(self):
		_bed_a, bed_b, request_name = self._pending_approval_transfer()
		nurse = "_test_xfer_cancel_dest_appr@example.com"
		self._assign_nurse_to_ward(nurse, resolve_board_ward(bed_b.name))
		frappe.set_user(nurse)
		try:
			cancel_transfer_request(request_name, "Cancelled at destination")
		finally:
			frappe.set_user("Administrator")
			frappe.db.delete("User Permission", {"user": nurse})
		self.assertEqual(
			STATUS_CANCELLED,
			frappe.db.get_value("Inpatient Transfer Request", request_name, "status"),
		)

	def test_pending_approval_cancel_denied_outside_source_and_destination(self):
		bed_a, bed_b, request_name = self._pending_approval_transfer()
		bed_c = create_beds("_Test Xfer Pending Appr C")[0]
		bed_c.operational_readiness = VACANT
		bed_c.save(ignore_permissions=True)
		self.assertNotEqual(resolve_board_ward(bed_c.name), resolve_board_ward(bed_a.name))
		self.assertNotEqual(resolve_board_ward(bed_c.name), resolve_board_ward(bed_b.name))

		nurse = "_test_xfer_cancel_out_appr@example.com"
		self._assign_nurse_to_ward(nurse, resolve_board_ward(bed_c.name))
		frappe.set_user(nurse)
		try:
			with self.assertRaises(frappe.PermissionError):
				cancel_transfer_request(request_name, "Should be denied")
		finally:
			frappe.set_user("Administrator")
			frappe.db.delete("User Permission", {"user": nurse})

	def _assign_nurse_to_ward(self, nurse: str, ward: str) -> None:
		if not frappe.db.exists("User", nurse):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": nurse,
					"first_name": "Xfer",
					"send_welcome_email": 0,
					"roles": [{"role": "Nursing User"}],
				}
			).insert(ignore_permissions=True)
		else:
			frappe.db.delete("Has Role", {"parent": nurse})
			frappe.get_doc("User", nurse).add_roles("Nursing User")
		frappe.db.delete("User Permission", {"user": nurse})
		add_user_permission("Healthcare Service Unit", ward, nurse, ignore_permissions=True)

	def test_source_ward_nurse_may_cancel_pending_arrival(self):
		self._enable_arrival_confirmation_only()
		bed_a = create_beds("_Test Xfer Cancel Source OK A")[0]
		bed_b = create_beds("_Test Xfer Cancel Source OK B")[0]
		for bed in (bed_a, bed_b):
			bed.operational_readiness = VACANT
			bed.save(ignore_permissions=True)
		self.assertNotEqual(resolve_board_ward(bed_a.name), resolve_board_ward(bed_b.name))

		nurse = "_test_xfer_cancel_source@example.com"
		if not frappe.db.exists("User", nurse):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": nurse,
					"first_name": "Source",
					"send_welcome_email": 0,
					"roles": [{"role": "Nursing User"}],
				}
			).insert(ignore_permissions=True)
		else:
			frappe.db.delete("Has Role", {"parent": nurse})
			frappe.get_doc("User", nurse).add_roles("Nursing User")

		frappe.db.delete("User Permission", {"user": nurse})
		add_user_permission(
			"Healthcare Service Unit",
			resolve_board_ward(bed_a.name),
			nurse,
			ignore_permissions=True,
		)

		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed_a.name, now_datetime())
		ip_record.reload()

		result = ip_record.transfer(bed_b.name, now_datetime(), leave_from=bed_a.name)
		request_name = result["transfer_request"]

		frappe.set_user(nurse)
		try:
			cancel_transfer_request(request_name, "Cancelled from source ward")
		finally:
			frappe.set_user("Administrator")
			frappe.db.delete("User Permission", {"user": nurse})

		self.assertEqual(
			STATUS_CANCELLED,
			frappe.db.get_value("Inpatient Transfer Request", request_name, "status"),
		)

	def test_pending_arrival_cancel_denied_outside_source_and_destination(self):
		self._enable_arrival_confirmation_only()
		bed_a = create_beds("_Test Xfer Cancel Scope A")[0]
		bed_b = create_beds("_Test Xfer Cancel Scope B")[0]
		bed_c = create_beds("_Test Xfer Cancel Scope C")[0]
		for bed in (bed_a, bed_b, bed_c):
			bed.operational_readiness = VACANT
			bed.save(ignore_permissions=True)
		self.assertNotEqual(resolve_board_ward(bed_a.name), resolve_board_ward(bed_b.name))
		self.assertNotEqual(resolve_board_ward(bed_b.name), resolve_board_ward(bed_c.name))

		nurse = "_test_xfer_cancel_scope@example.com"
		if not frappe.db.exists("User", nurse):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": nurse,
					"first_name": "Xfer",
					"send_welcome_email": 0,
					"roles": [{"role": "Nursing User"}],
				}
			).insert(ignore_permissions=True)
		else:
			frappe.db.delete("Has Role", {"parent": nurse})
			frappe.get_doc("User", nurse).add_roles("Nursing User")

		frappe.db.delete("User Permission", {"user": nurse})
		add_user_permission(
			"Healthcare Service Unit",
			resolve_board_ward(bed_c.name),
			nurse,
			ignore_permissions=True,
		)

		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed_a.name, now_datetime())
		ip_record.reload()

		result = ip_record.transfer(bed_b.name, now_datetime(), leave_from=bed_a.name)
		request_name = result["transfer_request"]
		self.assertEqual(
			STATUS_PENDING_ARRIVAL,
			frappe.db.get_value("Inpatient Transfer Request", request_name, "status"),
		)

		frappe.set_user(nurse)
		try:
			with self.assertRaises(frappe.PermissionError):
				cancel_transfer_request(request_name, "Should be denied")
		finally:
			frappe.set_user("Administrator")
			frappe.db.delete("User Permission", {"user": nurse})
