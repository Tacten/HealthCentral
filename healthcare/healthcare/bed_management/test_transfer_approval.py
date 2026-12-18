# Copyright (c) 2025, Tacten and contributors

import frappe
from frappe.permissions import add_user_permission
from frappe.utils import add_to_date, now_datetime

from healthcare.healthcare.api.bed_board import resolve_board_ward
from healthcare.healthcare.bed_management.operational_readiness import HELD_FOR_RETURN, VACANT
from healthcare.healthcare.bed_management.transfer_approval import (
	STATUS_CANCELLED,
	STATUS_PENDING_APPROVAL,
	STATUS_PENDING_ARRIVAL,
	STATUS_REJECTED,
	approve_transfer_request,
	build_pending_transfer_worklist,
	cancel_transfer_request,
	confirm_transfer_arrival,
	get_patient_pending_transfer,
	record_transfer_history,
	reject_transfer_request,
)
from healthcare.healthcare.api.bed_board import ALL_WARDS_KEY
from healthcare.healthcare.doctype.healthcare_service_unit.test_healthcare_service_unit import create_beds
from healthcare.healthcare.doctype.inpatient_record.inpatient_record import admit_patient
from healthcare.healthcare.doctype.inpatient_record.test_inpatient_record import create_inpatient
from healthcare.tests.utils import HealthcareTestSuite


class TestTransferApproval(HealthcareTestSuite):
	def tearDown(self):
		super().tearDown()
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
		unique = frappe.generate_hash(length=8)
		ot_type_label = f"_Test OT {ward_name} {unique}"
		ot_type = frappe.get_doc(
			{
				"doctype": "Healthcare Service Unit Type",
				"service_unit_type": ot_type_label,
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
		frappe.clear_cache(user=nurse)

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
		frappe.clear_cache(user=nurse)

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

	def test_ward_procedure_then_departure_transfer_history(self):
		"""Regression: ward move, procedure move, then leave OT must record each leg without sequence errors."""
		self._reset_transfer_policy()
		bed_02 = create_beds("_Test GW Bed 02")[0]
		bed_03 = create_beds("_Test GW Bed 03")[0]
		bed_04 = create_beds("_Test GW Bed 04")[0]
		ot_bed = self._create_ot_bed("_Test OT BHD")
		for bed in (bed_02, bed_03, bed_04, ot_bed):
			bed.operational_readiness = VACANT
			bed.save(ignore_permissions=True)

		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed_02.name, now_datetime())
		ip_record.reload()

		ip_record.transfer(bed_03.name, now_datetime(), leave_from=bed_02.name)
		ip_record.reload()

		ip_record.transfer(ot_bed.name, now_datetime(), txred=1)
		ip_record.reload()

		self.assertEqual(
			HELD_FOR_RETURN,
			frappe.db.get_value("Healthcare Service Unit", bed_03.name, "operational_readiness"),
		)
		self.assertEqual(
			"Occupied", frappe.db.get_value("Healthcare Service Unit", bed_03.name, "occupancy_status")
		)
		home_open = [
			row
			for row in ip_record.inpatient_occupancies
			if not row.left and not row.transferred_for_procedure and row.service_unit == bed_03.name
		]
		procedure_open = [
			row
			for row in ip_record.inpatient_occupancies
			if not row.left and row.transferred_for_procedure and row.service_unit == ot_bed.name
		]
		self.assertEqual(1, len(home_open))
		self.assertEqual(1, len(procedure_open))

		history = frappe.get_all(
			"Inpatient Transfer History",
			filters={"inpatient_record": ip_record.name},
			fields=["from_service_unit", "to_service_unit"],
			order_by="creation asc",
		)
		self.assertEqual(2, len(history))
		self.assertEqual(bed_02.name, history[0].from_service_unit)
		self.assertEqual(bed_03.name, history[0].to_service_unit)
		self.assertEqual(bed_03.name, history[1].from_service_unit)
		self.assertEqual(ot_bed.name, history[1].to_service_unit)

		ip_record.transfer(bed_04.name, now_datetime(), leave_from=ot_bed.name)
		ip_record.reload()

		history = frappe.get_all(
			"Inpatient Transfer History",
			filters={"inpatient_record": ip_record.name},
			fields=["from_service_unit", "to_service_unit"],
			order_by="creation asc",
		)
		self.assertEqual(3, len(history))
		self.assertEqual(ot_bed.name, history[2].from_service_unit)
		self.assertEqual(bed_04.name, history[2].to_service_unit)
		self.assertEqual(
			"Vacant", frappe.db.get_value("Healthcare Service Unit", bed_03.name, "occupancy_status")
		)
		self.assertEqual(
			"Occupied", frappe.db.get_value("Healthcare Service Unit", bed_04.name, "occupancy_status")
		)

	def test_return_from_ot_then_second_procedure_records_both_visits(self):
		"""GW-03 → OT → GW-03, then a second GW-03 → OT on the same admission."""
		self._reset_transfer_policy()
		ward_bed = create_beds("_Test GW Repeat Ward")[0]
		ot_bed = self._create_ot_bed("_Test GW Repeat OT")
		for bed in (ward_bed, ot_bed):
			bed.operational_readiness = VACANT
			bed.save(ignore_permissions=True)

		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, ward_bed.name, now_datetime())
		ip_record.reload()

		ip_record.transfer(ot_bed.name, now_datetime(), txred=1)
		ip_record.reload()
		ip_record.transfer(ward_bed.name, now_datetime(), leave_from=ot_bed.name, txred=0)
		ip_record.reload()
		ip_record.transfer(ot_bed.name, now_datetime(), txred=1)
		ip_record.reload()

		procedure_legs = frappe.get_all(
			"Inpatient Transfer History",
			filters={
				"inpatient_record": ip_record.name,
				"from_service_unit": ward_bed.name,
				"to_service_unit": ot_bed.name,
			},
			pluck="name",
		)
		self.assertEqual(2, len(procedure_legs))
		self.assertTrue(
			frappe.db.exists(
				"Inpatient Transfer History",
				{
					"inpatient_record": ip_record.name,
					"from_service_unit": ot_bed.name,
					"to_service_unit": ward_bed.name,
				},
			)
		)

	def test_repeated_normal_transfers_between_same_beds(self):
		self._reset_transfer_policy()
		bed_a = create_beds("_Test Repeat Ward A")[0]
		bed_b = create_beds("_Test Repeat Ward B")[0]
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
		ip_record.transfer(bed_a.name, now_datetime(), leave_from=bed_b.name)
		ip_record.reload()
		ip_record.transfer(bed_b.name, now_datetime(), leave_from=bed_a.name)
		ip_record.reload()

		a_to_b = frappe.get_all(
			"Inpatient Transfer History",
			filters={
				"inpatient_record": ip_record.name,
				"from_service_unit": bed_a.name,
				"to_service_unit": bed_b.name,
			},
			pluck="name",
		)
		self.assertEqual(2, len(a_to_b))

	def test_duplicate_transfer_history_event_is_idempotent(self):
		self._reset_transfer_policy()
		bed_a = create_beds("_Test Dup Hist A")[0]
		bed_b = create_beds("_Test Dup Hist B")[0]
		for bed in (bed_a, bed_b):
			bed.operational_readiness = VACANT
			bed.save(ignore_permissions=True)

		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)

		check_in = now_datetime()
		record_transfer_history(ip_record, bed_a.name, bed_b.name, check_in)
		record_transfer_history(ip_record, bed_a.name, bed_b.name, check_in)

		count = frappe.db.count(
			"Inpatient Transfer History",
			{"inpatient_record": ip_record.name},
		)
		self.assertEqual(1, count)

		later = add_to_date(check_in, minutes=10)
		record_transfer_history(ip_record, bed_b.name, bed_a.name, later)
		self.assertEqual(
			2,
			frappe.db.count("Inpatient Transfer History", {"inpatient_record": ip_record.name}),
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

	def test_pending_transfer_worklist_and_patient_lookup(self):
		self._enable_all_inter_ward_approval()
		bed_a = create_beds("_Test Worklist A")[0]
		bed_b = create_beds("_Test Worklist B")[0]
		for bed in (bed_a, bed_b):
			bed.operational_readiness = VACANT
			bed.save(ignore_permissions=True)

		dest_ward = resolve_board_ward(bed_b.name)
		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed_a.name, now_datetime())
		ip_record.reload()

		result = ip_record.transfer(bed_b.name, now_datetime(), leave_from=bed_a.name)
		self.assertTrue(result and result.get("transfer_request"))
		request_name = result["transfer_request"]

		by_ward = build_pending_transfer_worklist(dest_ward)
		self.assertTrue(any(row["name"] == request_name for row in by_ward))

		all_rows = build_pending_transfer_worklist(ALL_WARDS_KEY)
		self.assertTrue(any(row["name"] == request_name for row in all_rows))

		pending = get_patient_pending_transfer(ip_record.name)
		self.assertIsNotNone(pending)
		self.assertEqual(pending["name"], request_name)
		self.assertTrue(pending.get("can_approve") or pending.get("can_reject"))
