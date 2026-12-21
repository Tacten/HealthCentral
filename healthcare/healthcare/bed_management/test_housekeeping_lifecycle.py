# Copyright (c) 2025, Tacten and contributors

from unittest import mock

import frappe
from frappe.utils import add_to_date, now_datetime

from healthcare.healthcare.bed_management import housekeeping_task as hk_task_module
from healthcare.healthcare.bed_management.housekeeping_task import (
	HOUSEKEEPING_ROLE,
	amend_cancelled_housekeeping_task,
	assign_housekeeping_task,
	cancel_housekeeping_task,
	complete_housekeeping_cleaning,
	request_housekeeping_reclean,
	skip_cleaning_to_ready,
	start_housekeeping_cleaning,
	verify_housekeeping_task,
)
from healthcare.healthcare.bed_management.bed_unit_policy import bed_has_open_housekeeping_task
from healthcare.healthcare.bed_management.operational_readiness import (
	CLEANING,
	READY,
	is_bed_in_open_allocatable_pool,
	transition_operational_readiness,
)
from healthcare.healthcare.doctype.healthcare_service_unit.test_healthcare_service_unit import create_beds
from healthcare.healthcare.doctype.inpatient_record.inpatient_record import admit_patient, discharge_patient
from healthcare.healthcare.doctype.inpatient_record.test_inpatient_record import create_inpatient
from healthcare.tests.utils import HealthcareTestSuite


def _ensure_user_without_housekeeping_role(email: str) -> str:
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": "InvalidHK",
				"send_welcome_email": 0,
				"roles": [{"role": "Desk User"}],
			}
		).insert(ignore_permissions=True)
	else:
		frappe.db.delete("Has Role", {"parent": email, "role": "Housekeeping User"})
	return email

HOUSEKEEPER = "housekeeper@marleyhealth.io"


class TestHousekeepingLifecycle(HealthcareTestSuite):
	_patient_sequence = 0
	def setUp(self):
		super().setUp()
		self._ensure_housekeeper()
		frappe.db.set_single_value("Healthcare Settings", "bed_post_discharge_cleaning_required", 1)
		frappe.db.set_single_value("Healthcare Settings", "bed_housekeeping_due_hours", 2)
		frappe.db.set_single_value("Healthcare Settings", "allow_discharge_despite_unbilled_services", 1)
		frappe.db.set_single_value(
			"Healthcare Settings", "allow_discharge_despite_pending_healthcare_services", 1
		)

	def tearDown(self):
		frappe.set_user("Administrator")

	def _ensure_housekeeper(self):
		if not frappe.db.exists("Role", HOUSEKEEPING_ROLE):
			frappe.get_doc({"doctype": "Role", "role_name": HOUSEKEEPING_ROLE, "desk_access": 1}).insert(
				ignore_permissions=True
			)
		if not frappe.db.exists("User", HOUSEKEEPER):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": HOUSEKEEPER,
					"first_name": "House",
					"send_welcome_email": 0,
					"roles": [{"role": HOUSEKEEPING_ROLE}],
				}
			).insert(ignore_permissions=True)

	def _housekeeping_test_patient(self) -> str:
		TestHousekeepingLifecycle._patient_sequence += 1
		first_name = (
			f"_Test HK Patient {TestHousekeepingLifecycle._patient_sequence}-"
			f"{frappe.generate_hash(length=6)}"
		)
		patient = frappe.get_doc(
			{
				"doctype": "Patient",
				"first_name": first_name,
				"sex": "Male",
				"customer_group": "Individual",
			}
		)
		patient.insert(ignore_permissions=True)
		return patient.name

	def _discharge_to_cleaning(self, bed_name: str):
		patient = self._housekeeping_test_patient()
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed_name, now_datetime())
		discharge_patient(ip_record)
		return frappe.db.get_value(
			"Bed Housekeeping Task",
			{"service_unit": bed_name, "status": "Open"},
			"name",
		)

	def test_cleaning_lifecycle_requires_verification_before_bed_ready(self):
		bed = create_beds("_Test HK Lifecycle")[0]
		bed.operational_readiness = READY
		bed.save()
		task_name = self._discharge_to_cleaning(bed.name)

		self.assertEqual(
			CLEANING, frappe.db.get_value("Healthcare Service Unit", bed.name, "operational_readiness")
		)
		self.assertFalse(is_bed_in_open_allocatable_pool(bed.name))

		frappe.set_user(HOUSEKEEPER)
		assign_housekeeping_task(task_name)
		start_housekeeping_cleaning(task_name)
		complete_housekeeping_cleaning(task_name)

		frappe.set_user("Administrator")
		self.assertEqual(
			"Pending Verification",
			frappe.db.get_value("Bed Housekeeping Task", task_name, "status"),
		)
		self.assertEqual(
			CLEANING, frappe.db.get_value("Healthcare Service Unit", bed.name, "operational_readiness")
		)

		verify_housekeeping_task(task_name)
		self.assertEqual(
			READY, frappe.db.get_value("Healthcare Service Unit", bed.name, "operational_readiness")
		)
		self.assertTrue(is_bed_in_open_allocatable_pool(bed.name))

		task = frappe.get_doc("Bed Housekeeping Task", task_name)
		self.assertTrue(task.cleaning_started_on)
		self.assertTrue(task.cleaning_ended_on)
		self.assertTrue(task.verified_on)

	def test_overdue_flag_when_past_due_by(self):
		bed = create_beds("_Test HK Overdue")[0]
		bed.operational_readiness = READY
		bed.save()
		task_name = self._discharge_to_cleaning(bed.name)
		past = add_to_date(now_datetime(), hours=-3)
		frappe.db.set_value("Bed Housekeeping Task", task_name, "due_by", past, update_modified=False)
		task = frappe.get_doc("Bed Housekeeping Task", task_name)
		task.save()
		self.assertEqual(1, task.is_overdue)

	def test_cannot_leave_cleaning_while_housekeeping_task_active(self):
		bed = create_beds("_Test HK Admin Bypass")[0]
		bed.operational_readiness = READY
		bed.save()
		task_name = self._discharge_to_cleaning(bed.name)
		frappe.set_user(HOUSEKEEPER)
		assign_housekeeping_task(task_name)
		start_housekeeping_cleaning(task_name)
		complete_housekeeping_cleaning(task_name)
		frappe.set_user("Administrator")

		self.assertEqual(
			CLEANING, frappe.db.get_value("Healthcare Service Unit", bed.name, "operational_readiness")
		)
		self.assertTrue(bed_has_open_housekeeping_task(bed.name))
		with self.assertRaises(frappe.ValidationError):
			transition_operational_readiness(bed.name, READY)
		self.assertFalse(is_bed_in_open_allocatable_pool(bed.name))

	def test_form_assignment_moves_task_to_assigned(self):
		bed = create_beds("_Test HK Form Assign")[0]
		bed.operational_readiness = READY
		bed.save()
		task_name = self._discharge_to_cleaning(bed.name)
		task = frappe.get_doc("Bed Housekeeping Task", task_name)
		task.assigned_to = HOUSEKEEPER
		task.save()
		self.assertEqual("Assigned", frappe.db.get_value("Bed Housekeeping Task", task_name, "status"))

	def test_save_syncs_open_status_when_assignee_already_set(self):
		bed = create_beds("_Test HK Open Assigned Sync")[0]
		bed.operational_readiness = READY
		bed.save()
		task_name = self._discharge_to_cleaning(bed.name)
		frappe.db.set_value(
			"Bed Housekeeping Task",
			task_name,
			{"assigned_to": HOUSEKEEPER, "status": "Open"},
			update_modified=False,
		)
		task = frappe.get_doc("Bed Housekeeping Task", task_name)
		task.save()
		self.assertEqual("Assigned", frappe.db.get_value("Bed Housekeeping Task", task_name, "status"))

	def test_form_assignment_rejects_non_housekeeping_assignee(self):
		bed = create_beds("_Test HK Form Bad Assignee")[0]
		bed.operational_readiness = READY
		bed.save()
		task_name = self._discharge_to_cleaning(bed.name)
		task = frappe.get_doc("Bed Housekeeping Task", task_name)
		task.assigned_to = _ensure_user_without_housekeeping_role("_test_invalid_hk_assignee@example.com")
		with self.assertRaises(frappe.ValidationError):
			task.save()

	def test_nursing_cannot_assign_non_housekeeping_user(self):
		bed = create_beds("_Test HK Bad Assignee")[0]
		bed.operational_readiness = READY
		bed.save()
		task_name = self._discharge_to_cleaning(bed.name)

		nurse = "_test_hk_nurse_bad_assign@example.com"
		if not frappe.db.exists("User", nurse):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": nurse,
					"first_name": "NurseBadAssign",
					"send_welcome_email": 0,
					"roles": [{"role": "Nursing User"}],
				}
			).insert(ignore_permissions=True)
		else:
			frappe.db.delete("Has Role", {"parent": nurse})
			frappe.get_doc("User", nurse).add_roles("Nursing User")

		frappe.set_user(nurse)
		try:
			invalid = _ensure_user_without_housekeeping_role("_test_hk_nurse_bad_assign_target@example.com")
			with self.assertRaises((frappe.ValidationError, frappe.PermissionError)):
				assign_housekeeping_task(task_name, invalid)
		finally:
			frappe.set_user("Administrator")

	def test_housekeeper_cannot_assign_other_user(self):
		bed = create_beds("_Test HK Pickup Assign")[0]
		bed.operational_readiness = READY
		bed.save()
		task_name = self._discharge_to_cleaning(bed.name)

		frappe.set_user(HOUSEKEEPER)
		with self.assertRaises(frappe.PermissionError):
			assign_housekeeping_task(task_name, "Administrator")

	def test_nursing_can_reassign_housekeeping_task(self):
		bed = create_beds("_Test HK Nurse Reassign")[0]
		bed.operational_readiness = READY
		bed.save()
		task_name = self._discharge_to_cleaning(bed.name)
		frappe.set_user("Administrator")
		assign_housekeeping_task(task_name, HOUSEKEEPER)

		nurse = "_test_hk_nurse_reassign@example.com"
		if not frappe.db.exists("User", nurse):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": nurse,
					"first_name": "NurseReassign",
					"send_welcome_email": 0,
					"roles": [{"role": "Nursing User"}],
				}
			).insert(ignore_permissions=True)
		else:
			frappe.db.delete("Has Role", {"parent": nurse})
			frappe.get_doc("User", nurse).add_roles("Nursing User")

		frappe.set_user(nurse)
		try:
			other = "_test_hk_other@example.com"
			if not frappe.db.exists("User", other):
				frappe.get_doc(
					{
						"doctype": "User",
						"email": other,
						"first_name": "OtherHK",
						"send_welcome_email": 0,
						"roles": [{"role": "Housekeeping User"}],
					}
				).insert(ignore_permissions=True)
			assign_housekeeping_task(task_name, other)
			self.assertEqual(other, frappe.db.get_value("Bed Housekeeping Task", task_name, "assigned_to"))
		finally:
			frappe.set_user("Administrator")

	def test_housekeeper_cannot_reassign_assigned_task(self):
		bed = create_beds("_Test HK Reassign")[0]
		bed.operational_readiness = READY
		bed.save()
		task_name = self._discharge_to_cleaning(bed.name)
		frappe.set_user("Administrator")
		task = frappe.get_doc("Bed Housekeeping Task", task_name)
		task.assigned_to = "Administrator"
		task.status = "Assigned"
		task.flags.via_housekeeping_lifecycle = True
		task.save()

		frappe.set_user(HOUSEKEEPER)
		with self.assertRaises(frappe.PermissionError):
			assign_housekeeping_task(task_name, HOUSEKEEPER)

	def test_staff_may_reassign_housekeeping_worker(self):
		bed = create_beds("_Test HK Staff Reassign")[0]
		bed.operational_readiness = READY
		bed.save()
		task_name = self._discharge_to_cleaning(bed.name)
		frappe.set_user("Administrator")
		task = frappe.get_doc("Bed Housekeeping Task", task_name)
		task.assigned_to = "Administrator"
		task.status = "Assigned"
		task.flags.via_housekeeping_lifecycle = True
		task.save()

		assign_housekeeping_task(task_name, HOUSEKEEPER)
		self.assertEqual(
			HOUSEKEEPER,
			frappe.db.get_value("Bed Housekeeping Task", task_name, "assigned_to"),
		)

	def test_service_unit_cannot_change_after_create(self):
		bed_a = create_beds("_Test HK Bed A")[0]
		bed_b = create_beds("_Test HK Bed B")[0]
		bed_a.operational_readiness = READY
		bed_a.save()
		task_name = self._discharge_to_cleaning(bed_a.name)
		task = frappe.get_doc("Bed Housekeeping Task", task_name)
		task.service_unit = bed_b.name
		with self.assertRaises(frappe.ValidationError):
			task.save()

	def test_housekeeper_cannot_read_unrelated_inpatient_record(self):
		bed = create_beds("_Test HK Chart")[0]
		bed.operational_readiness = READY
		bed.save()
		self._discharge_to_cleaning(bed.name)
		ip_name = frappe.db.get_value("Bed Housekeeping Task", {"service_unit": bed.name}, "inpatient_record")

		frappe.set_user(HOUSEKEEPER)
		self.assertFalse(frappe.has_permission("Inpatient Record", "read", ip_name))
		self.assertFalse(
			frappe.has_permission(
				"Patient", "read", frappe.db.get_value("Inpatient Record", ip_name, "patient")
			)
		)

	def test_housekeeper_cannot_verify_own_cleaning(self):
		bed = create_beds("_Test HK Self Verify")[0]
		bed.operational_readiness = READY
		bed.save()
		task_name = self._discharge_to_cleaning(bed.name)

		frappe.set_user(HOUSEKEEPER)
		assign_housekeeping_task(task_name)
		start_housekeeping_cleaning(task_name)
		complete_housekeeping_cleaning(task_name)
		with self.assertRaises(frappe.PermissionError):
			verify_housekeeping_task(task_name)
		frappe.set_user("Administrator")

	def test_direct_housekeeping_task_create_blocked(self):
		bed = create_beds("_Test HK Direct Create")[0]
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc(
				{
					"doctype": "Bed Housekeeping Task",
					"service_unit": bed.name,
					"status": "Open",
				}
			).insert()

	def test_reclean_keeps_bed_cleaning_until_verified(self):
		bed = create_beds("_Test HK Reclean")[0]
		bed.operational_readiness = READY
		bed.save()
		task_name = self._discharge_to_cleaning(bed.name)

		frappe.set_user(HOUSEKEEPER)
		assign_housekeeping_task(task_name)
		start_housekeeping_cleaning(task_name)
		complete_housekeeping_cleaning(task_name)
		frappe.set_user("Administrator")

		request_housekeeping_reclean(task_name, "High-touch surfaces missed.")
		task = frappe.get_doc("Bed Housekeeping Task", task_name)
		self.assertEqual("In Progress", task.status)
		self.assertEqual(1, task.is_reclean)
		self.assertEqual("High-touch surfaces missed.", task.exception_remarks)
		self.assertIsNone(task.cleaning_ended_on)
		self.assertEqual(
			CLEANING, frappe.db.get_value("Healthcare Service Unit", bed.name, "operational_readiness")
		)
		self.assertFalse(is_bed_in_open_allocatable_pool(bed.name))

		complete_housekeeping_cleaning(task_name)
		verify_housekeeping_task(task_name)
		self.assertEqual(
			READY, frappe.db.get_value("Healthcare Service Unit", bed.name, "operational_readiness")
		)

	def test_amend_cancelled_task_creates_replacement_and_verifies_to_ready(self):
		bed = create_beds("_Test HK Amend")[0]
		bed.operational_readiness = READY
		bed.save()
		task_name = self._discharge_to_cleaning(bed.name)

		cancel_housekeeping_task(task_name, reason="Cancelled by mistake.")
		self.assertEqual(
			CLEANING, frappe.db.get_value("Healthcare Service Unit", bed.name, "operational_readiness")
		)

		replacement = amend_cancelled_housekeeping_task(task_name, "Re-open cleaning workflow.")
		replacement_doc = frappe.get_doc("Bed Housekeeping Task", replacement)
		self.assertEqual("Open", replacement_doc.status)
		self.assertEqual(task_name, replacement_doc.amended_from)
		self.assertEqual(bed.name, replacement_doc.service_unit)
		self.assertEqual(
			CLEANING, frappe.db.get_value("Healthcare Service Unit", bed.name, "operational_readiness")
		)
		self.assertFalse(is_bed_in_open_allocatable_pool(bed.name))

		frappe.set_user(HOUSEKEEPER)
		assign_housekeeping_task(replacement)
		start_housekeeping_cleaning(replacement)
		complete_housekeeping_cleaning(replacement)
		frappe.set_user("Administrator")
		verify_housekeeping_task(replacement)
		self.assertEqual(
			READY, frappe.db.get_value("Healthcare Service Unit", bed.name, "operational_readiness")
		)

	def test_amend_rejected_when_active_task_exists(self):
		bed = create_beds("_Test HK Amend Active")[0]
		bed.operational_readiness = READY
		bed.save()
		first = self._discharge_to_cleaning(bed.name)
		cancel_housekeeping_task(first, reason="Wrong cancel.")
		second = amend_cancelled_housekeeping_task(first, "First replacement.")
		self.assertEqual("Open", frappe.db.get_value("Bed Housekeeping Task", second, "status"))
		with self.assertRaises(frappe.ValidationError):
			amend_cancelled_housekeeping_task(first, "Duplicate amend.")

	def test_cancel_last_task_leaves_bed_in_cleaning(self):
		bed = create_beds("_Test HK Cancel")[0]
		bed.operational_readiness = READY
		bed.save()
		task_name = self._discharge_to_cleaning(bed.name)

		cancel_housekeeping_task(task_name, reason="Patient readmitted.")
		self.assertEqual("Cancelled", frappe.db.get_value("Bed Housekeeping Task", task_name, "status"))
		self.assertEqual(
			CLEANING, frappe.db.get_value("Healthcare Service Unit", bed.name, "operational_readiness")
		)
		self.assertFalse(is_bed_in_open_allocatable_pool(bed.name))

	def test_skip_cleaning_to_ready_closes_tasks(self):
		bed = create_beds("_Test HK Skip")[0]
		bed.operational_readiness = READY
		bed.save()
		task_name = self._discharge_to_cleaning(bed.name)

		skip_cleaning_to_ready(bed.name, reason="Emergency turnaround.")
		self.assertEqual("Cancelled", frappe.db.get_value("Bed Housekeeping Task", task_name, "status"))
		self.assertEqual(
			READY, frappe.db.get_value("Healthcare Service Unit", bed.name, "operational_readiness")
		)
		self.assertTrue(is_bed_in_open_allocatable_pool(bed.name))

	def test_nursing_cannot_skip_cleaning_to_ready(self):
		bed = create_beds("_Test HK Nurse Skip")[0]
		bed.operational_readiness = READY
		bed.save()
		self._discharge_to_cleaning(bed.name)

		nurse = "_test_hk_nurse_skip@example.com"
		if not frappe.db.exists("User", nurse):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": nurse,
					"first_name": "NurseSkip",
					"send_welcome_email": 0,
					"roles": [{"role": "Nursing User"}],
				}
			).insert(ignore_permissions=True)
		else:
			frappe.db.delete("Has Role", {"parent": nurse})
			frappe.get_doc("User", nurse).add_roles("Nursing User")

		frappe.set_user(nurse)
		try:
			with self.assertRaises(frappe.PermissionError):
				skip_cleaning_to_ready(bed.name, reason="Nurse bypass.")
			self.assertEqual(
				CLEANING, frappe.db.get_value("Healthcare Service Unit", bed.name, "operational_readiness")
			)
		finally:
			frappe.set_user("Administrator")

	def test_verify_acquires_bed_lock_before_task_lock(self):
		bed = create_beds("_Test HK Lock Order")[0]
		bed.operational_readiness = READY
		bed.save()
		task_name = self._discharge_to_cleaning(bed.name)

		frappe.set_user(HOUSEKEEPER)
		assign_housekeeping_task(task_name)
		start_housekeeping_cleaning(task_name)
		complete_housekeeping_cleaning(task_name)
		frappe.set_user("Administrator")

		lock_order: list[str] = []
		real_bed_lock = hk_task_module.lock_inpatient_bed_for_housekeeping
		real_task_lock = hk_task_module._load_housekeeping_task_for_update

		def track_bed(service_unit: str) -> None:
			lock_order.append("bed")
			return real_bed_lock(service_unit)

		def track_task(name: str):
			lock_order.append("task")
			return real_task_lock(name)

		with (
			mock.patch.object(hk_task_module, "lock_inpatient_bed_for_housekeeping", side_effect=track_bed),
			mock.patch.object(hk_task_module, "_load_housekeeping_task_for_update", side_effect=track_task),
		):
			verify_housekeeping_task(task_name)

		self.assertEqual(["bed", "task"], lock_order)
