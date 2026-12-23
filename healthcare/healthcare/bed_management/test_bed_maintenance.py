# Copyright (c) 2025, Tacten and contributors

import frappe

from healthcare.healthcare.bed_management.bed_block import (
	assert_bed_available_for_reservation,
	block_bed,
	start_maintenance_hold,
)
from healthcare.healthcare.bed_management.bed_maintenance import (
	assign_maintenance_task,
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
	transition_operational_readiness,
)
from healthcare.healthcare.doctype.healthcare_service_unit.test_healthcare_service_unit import create_beds
from healthcare.healthcare.doctype.inpatient_record.inpatient_record import admit_patient
from healthcare.healthcare.doctype.inpatient_record.test_inpatient_record import create_inpatient
from healthcare.tests.utils import HealthcareTestSuite


def _ensure_user_without_maintenance_role(email: str) -> str:
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": "InvalidMaint",
				"send_welcome_email": 0,
				"roles": [{"role": "Desk User"}],
			}
		).insert(ignore_permissions=True)
	else:
		frappe.db.delete("Has Role", {"parent": email, "role": "Maintenance User"})
	return email


class TestBedMaintenance(HealthcareTestSuite):
	_patient_sequence = 0

	@classmethod
	def _create_test_patient(cls) -> str:
		TestBedMaintenance._patient_sequence += 1
		first_name = (
			f"_Test Maint Patient {TestBedMaintenance._patient_sequence}-{frappe.generate_hash(length=6)}"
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

	def test_start_maintenance_rejects_physically_occupied_bed(self):
		bed = create_beds("_Test Maint Occupied")[0]
		patient = self._create_test_patient()
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed.name, frappe.utils.now_datetime())

		with self.assertRaises(frappe.ValidationError):
			start_bed_maintenance(bed.name, "Should not start while occupied")

	def test_start_maintenance_hold_creates_task(self):
		bed = create_beds("_Test Maint Hold API")[0]
		task_name = start_maintenance_hold(bed.name, "Scheduled repair")
		self.assertTrue(frappe.db.exists("Bed Maintenance Task", task_name))
		self.assertEqual(
			MAINTENANCE, frappe.db.get_value("Healthcare Service Unit", bed.name, "operational_readiness")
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

	def test_maintenance_user_may_start_without_bed_write(self):
		bed = create_beds("_Test Maint User Start")[0]
		user = "_test_maint_user@example.com"
		if not frappe.db.exists("User", user):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": user,
					"first_name": "Maint",
					"send_welcome_email": 0,
					"roles": [{"role": "Maintenance User"}],
				}
			).insert(ignore_permissions=True)
		else:
			frappe.db.delete("Has Role", {"parent": user})
			frappe.get_doc("User", user).add_roles("Maintenance User")

		frappe.set_user(user)
		try:
			start_bed_maintenance(bed.name, "Fixture repair")
		finally:
			frappe.set_user("Administrator")

		self.assertTrue(frappe.db.exists("Bed Maintenance Task", {"service_unit": bed.name}))

	def test_form_save_rejects_invalid_maintenance_assignee(self):
		bed = create_beds("_Test Maint Bad Assign")[0]
		task_name = start_bed_maintenance(bed.name, "Plumbing")
		task = frappe.get_doc("Bed Maintenance Task", task_name)
		task.assigned_to = _ensure_user_without_maintenance_role("_test_invalid_maint_assignee@example.com")
		with self.assertRaises(frappe.ValidationError):
			task.save()

	def test_cannot_make_bed_allocatable_while_maintenance_active(self):
		bed = create_beds("_Test Maint Ready Bypass")[0]
		bed.operational_readiness = READY
		bed.save()
		start_bed_maintenance(bed.name, "Electrical")
		with self.assertRaises(frappe.ValidationError):
			transition_operational_readiness(bed.name, READY, reason="Bypass RTS")
		self.assertFalse(is_bed_in_open_allocatable_pool(bed.name))

	def test_worker_cannot_reassign_assigned_task(self):
		bed = create_beds("_Test Maint Reassign")[0]
		task_name = start_bed_maintenance(bed.name, "HVAC work")
		task = frappe.get_doc("Bed Maintenance Task", task_name)
		task.assigned_to = "Administrator"
		task.flags.via_maintenance_lifecycle = True
		task.save()

		user = "_test_maint_worker@example.com"
		if not frappe.db.exists("User", user):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": user,
					"first_name": "Worker",
					"send_welcome_email": 0,
					"roles": [{"role": "Maintenance User"}],
				}
			).insert(ignore_permissions=True)
		else:
			frappe.db.delete("Has Role", {"parent": user})
			frappe.get_doc("User", user).add_roles("Maintenance User")

		frappe.set_user(user)
		try:
			with self.assertRaises(frappe.PermissionError):
				assign_maintenance_task(task_name, user)
		finally:
			frappe.set_user("Administrator")

	def test_cannot_leave_maintenance_while_task_active(self):
		bed = create_beds("_Test Maint Admin Bypass")[0]
		start_bed_maintenance(bed.name, "Pending RTS")
		task_name = self._task_for_bed(bed.name)
		begin_maintenance_work(task_name)
		complete_maintenance_work(task_name)

		frappe.set_user("Administrator")
		with self.assertRaises(frappe.ValidationError):
			transition_operational_readiness(bed.name, READY)
		self.assertFalse(is_bed_in_open_allocatable_pool(bed.name))

	def test_service_unit_cannot_change_after_create(self):
		bed_a = create_beds("_Test Maint Bed A")[0]
		bed_b = create_beds("_Test Maint Bed B")[0]
		task_name = start_bed_maintenance(bed_a.name, "Lock bed link")
		task = frappe.get_doc("Bed Maintenance Task", task_name)
		task.service_unit = bed_b.name
		with self.assertRaises(frappe.ValidationError):
			task.save()

	def test_active_maintenance_task_cannot_be_deleted(self):
		bed = create_beds("_Test Maint No Delete")[0]
		task_name = start_bed_maintenance(bed.name, "No delete")
		with self.assertRaises(frappe.ValidationError):
			frappe.delete_doc("Bed Maintenance Task", task_name)

	def test_direct_maintenance_task_create_blocked(self):
		bed = create_beds("_Test Maint Direct Create")[0]
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc(
				{
					"doctype": "Bed Maintenance Task",
					"service_unit": bed.name,
					"status": "Open",
					"reason": "Direct create",
				}
			).insert()

	def test_begin_work_assigns_open_task_to_worker(self):
		bed = create_beds("_Test Maint Begin Assign")[0]
		task_name = start_bed_maintenance(bed.name, "Auto assign on begin")
		user = "_test_maint_begin@example.com"
		if not frappe.db.exists("User", user):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": user,
					"first_name": "Begin",
					"send_welcome_email": 0,
					"roles": [{"role": "Maintenance User"}],
				}
			).insert(ignore_permissions=True)
		else:
			frappe.db.delete("Has Role", {"parent": user})
			frappe.get_doc("User", user).add_roles("Maintenance User")

		frappe.set_user(user)
		try:
			begin_maintenance_work(task_name)
		finally:
			frappe.set_user("Administrator")

		self.assertEqual(
			user,
			frappe.db.get_value("Bed Maintenance Task", task_name, "assigned_to"),
		)
		self.assertEqual(
			"In Progress",
			frappe.db.get_value("Bed Maintenance Task", task_name, "status"),
		)

	def test_nursing_user_sees_all_maintenance_tasks(self):
		bed = create_beds("_Test Maint Nursing List")[0]
		task_name = start_bed_maintenance(bed.name, "Nursing visibility")
		nurse = "_test_maint_nurse_list@example.com"
		if not frappe.db.exists("User", nurse):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": nurse,
					"first_name": "ListNurse",
					"send_welcome_email": 0,
					"roles": [{"role": "Nursing User"}],
				}
			).insert(ignore_permissions=True)
		else:
			frappe.db.delete("Has Role", {"parent": nurse})
			frappe.get_doc("User", nurse).add_roles("Nursing User")

		frappe.set_user(nurse)
		try:
			visible = set(frappe.get_list("Bed Maintenance Task", pluck="name"))
			self.assertIn(task_name, visible)
		finally:
			frappe.set_user("Administrator")

	def test_maintenance_user_only_sees_assigned_or_open_tasks(self):
		bed_a = create_beds("_Test Maint Scope A")[0]
		bed_b = create_beds("_Test Maint Scope B")[0]
		open_task = start_bed_maintenance(bed_a.name, "Scope test open")
		assigned_task = start_bed_maintenance(bed_b.name, "Scope test assigned")
		frappe.db.set_value(
			"Bed Maintenance Task",
			assigned_task,
			{"assigned_to": "Administrator", "status": "In Progress"},
			update_modified=False,
		)

		user = "_test_maint_scope@example.com"
		if not frappe.db.exists("User", user):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": user,
					"first_name": "Scope",
					"send_welcome_email": 0,
					"roles": [{"role": "Maintenance User"}],
				}
			).insert(ignore_permissions=True)
		else:
			frappe.db.delete("Has Role", {"parent": user})
			frappe.get_doc("User", user).add_roles("Maintenance User")

		frappe.set_user(user)
		try:
			visible = set(frappe.get_list("Bed Maintenance Task", pluck="name"))
			self.assertIn(open_task, visible)
			self.assertNotIn(assigned_task, visible)
			self.assertFalse(frappe.has_permission("Bed Maintenance Task", "read", assigned_task))
		finally:
			frappe.set_user("Administrator")

	def test_maintenance_worker_cannot_confirm_return_to_service(self):
		bed = create_beds("_Test Maint RTS Perm")[0]
		task_name = start_bed_maintenance(bed.name, "Fixture repair")
		user = "_test_maint_rts@example.com"
		if not frappe.db.exists("User", user):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": user,
					"first_name": "RTS",
					"send_welcome_email": 0,
					"roles": [{"role": "Maintenance User"}],
				}
			).insert(ignore_permissions=True)
		else:
			frappe.db.delete("Has Role", {"parent": user})
			frappe.get_doc("User", user).add_roles("Maintenance User")

		frappe.set_user(user)
		try:
			begin_maintenance_work(task_name)
			complete_maintenance_work(task_name)
			with self.assertRaises(frappe.PermissionError):
				confirm_return_to_service(task_name)
		finally:
			frappe.set_user("Administrator")

	def test_nursing_may_reassign_in_progress_maintenance(self):
		bed = create_beds("_Test Maint Nursing Reassign")[0]
		task_name = start_bed_maintenance(bed.name, "Panel repair")
		worker = "_test_maint_reassign_ok@example.com"
		if not frappe.db.exists("User", worker):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": worker,
					"first_name": "Fix",
					"send_welcome_email": 0,
					"roles": [{"role": "Maintenance User"}],
				}
			).insert(ignore_permissions=True)
		else:
			frappe.db.delete("Has Role", {"parent": worker})
			frappe.get_doc("User", worker).add_roles("Maintenance User")

		frappe.set_user(worker)
		begin_maintenance_work(task_name)
		frappe.set_user("Administrator")

		nurse = "_test_maint_nurse@example.com"
		if not frappe.db.exists("User", nurse):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": nurse,
					"first_name": "Nurse",
					"send_welcome_email": 0,
					"roles": [{"role": "Nursing User"}],
				}
			).insert(ignore_permissions=True)
		else:
			frappe.db.delete("Has Role", {"parent": nurse})
			frappe.get_doc("User", nurse).add_roles("Nursing User")

		frappe.set_user(nurse)
		try:
			assign_maintenance_task(task_name, worker)
		finally:
			frappe.set_user("Administrator")

		self.assertEqual(worker, frappe.db.get_value("Bed Maintenance Task", task_name, "assigned_to"))

	def test_return_to_service_honors_vacant_only_setting(self):
		frappe.db.set_single_value("Healthcare Settings", "bed_restrict_allocatable_to_vacant", 1)
		bed = create_beds("_Test Maint Vacant RTS")[0]
		bed.operational_readiness = READY
		bed.save()
		task_name = start_bed_maintenance(bed.name, "Mattress replacement")
		begin_maintenance_work(task_name)
		complete_maintenance_work(task_name)
		confirm_return_to_service(task_name)
		self.assertEqual(
			VACANT, frappe.db.get_value("Healthcare Service Unit", bed.name, "operational_readiness")
		)
		frappe.db.set_single_value("Healthcare Settings", "bed_restrict_allocatable_to_vacant", 0)

	def test_admit_rejects_maintenance_bed(self):
		bed = create_beds("_Test Maint Admit")[0]
		start_bed_maintenance(bed.name, "Fixture repair")
		ip_record = create_inpatient(self._create_test_patient())
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		with self.assertRaises(frappe.ValidationError):
			admit_patient(ip_record, bed.name, frappe.utils.now_datetime())
