# Copyright (c) 2025, Tacten and contributors

from unittest.mock import patch

import frappe
from frappe.permissions import add_user_permission
from frappe.utils import now_datetime

from healthcare.healthcare.bed_management.housekeeping_task import (
	HOUSEKEEPING_ACTIVE_STATUSES,
	cancel_housekeeping_task,
)
from healthcare.healthcare.bed_management.patient_transport import (
	MOVEMENT_TRANSFER,
	STATUS_ARRIVAL_CONFIRMED,
	STATUS_IN_TRANSIT,
	STATUS_TRANSPORT_COMPLETE,
	cancel_transport,
	complete_transport,
	confirm_transport_arrival,
	create_transport_request,
	start_transport,
)
from healthcare.healthcare.doctype.inpatient_record.inpatient_record import admit_patient
from healthcare.healthcare.doctype.inpatient_record.test_inpatient_record import (
	create_inpatient,
	get_healthcare_service_unit,
)
from healthcare.tests.test_chart_access import NURSE
from healthcare.tests.utils import HealthcareTestSuite


class TestPatientTransport(HealthcareTestSuite):
	def setUp(self):
		super().setUp()
		self._release_occupancy_bed()
		frappe.db.sql("delete from `tabPatient Transport Request`")
		frappe.db.sql("delete from `tabInpatient Record`")
		self.patient = frappe.get_list("Patient", pluck="name")[0]
		self.ward_bed = get_healthcare_service_unit()
		self.ot_unit = "_Test HSU - OT - _TC"

	def tearDown(self):
		frappe.set_user("Administrator")
		super().tearDown()

	def _release_occupancy_bed(self):
		bed = "_Test HSU - Occupancy - _TC"
		open_tasks = frappe.get_all(
			"Bed Housekeeping Task",
			filters={"service_unit": bed, "status": ["in", list(HOUSEKEEPING_ACTIVE_STATUSES)]},
			fields=["name", "inpatient_record"],
		)
		for task in open_tasks:
			if task.inpatient_record and not frappe.db.exists("Inpatient Record", task.inpatient_record):
				frappe.db.set_value("Bed Housekeeping Task", task.name, "inpatient_record", None)
			cancel_housekeeping_task(task.name, reason="Transport test cleanup.")
		frappe.db.set_value(
			"Healthcare Service Unit",
			bed,
			{"inpatient_occupancy": 0, "occupancy_status": "Vacant", "operational_readiness": "Vacant"},
		)

	def _admitted_record(self):
		ip = create_inpatient(self.patient)
		ip.expected_length_of_stay = 0
		ip.save(ignore_permissions=True)
		admit_patient(ip, self.ward_bed, now_datetime())
		ip.reload()
		return ip

	def test_start_transport_updates_status(self):
		ip = self._admitted_record()
		request = create_transport_request(
			ip.name,
			self.ward_bed,
			self.ot_unit,
			movement_context=MOVEMENT_TRANSFER,
		)
		start_transport(request.name)
		self.assertEqual(
			STATUS_IN_TRANSIT,
			frappe.db.get_value("Patient Transport Request", request.name, "status"),
		)

	def test_desk_cannot_change_status_directly(self):
		ip = self._admitted_record()
		request = create_transport_request(
			ip.name,
			self.ward_bed,
			self.ot_unit,
			movement_context=MOVEMENT_TRANSFER,
		)
		doc = frappe.get_doc("Patient Transport Request", request.name)
		doc.status = STATUS_IN_TRANSIT
		self.assertRaises(frappe.ValidationError, doc.save)

	def test_complete_transport_does_not_change_occupancy(self):
		ip = self._admitted_record()
		occupancy_before = tuple((row.service_unit, row.left) for row in ip.inpatient_occupancies)
		bed_status_before = frappe.db.get_value("Healthcare Service Unit", self.ward_bed, "occupancy_status")

		request = create_transport_request(
			ip.name,
			self.ward_bed,
			self.ot_unit,
			movement_context=MOVEMENT_TRANSFER,
		)
		start_transport(request.name)
		complete_transport(request.name)

		ip.reload()
		occupancy_after = tuple((row.service_unit, row.left) for row in ip.inpatient_occupancies)
		bed_status_after = frappe.db.get_value("Healthcare Service Unit", self.ward_bed, "occupancy_status")

		self.assertEqual(occupancy_before, occupancy_after)
		self.assertEqual(bed_status_before, bed_status_after)
		self.assertEqual(
			STATUS_TRANSPORT_COMPLETE,
			frappe.db.get_value("Patient Transport Request", request.name, "status"),
		)

	def test_arrival_confirmation_when_policy_enabled(self):
		frappe.db.set_single_value("Healthcare Settings", "require_transport_arrival_confirmation", 1)
		ip = self._admitted_record()
		request = create_transport_request(
			ip.name,
			self.ward_bed,
			self.ot_unit,
			movement_context=MOVEMENT_TRANSFER,
		)
		complete_transport(request.name)
		confirm_transport_arrival(request.name)
		self.assertEqual(
			STATUS_ARRIVAL_CONFIRMED,
			frappe.db.get_value("Patient Transport Request", request.name, "status"),
		)
		frappe.db.set_single_value("Healthcare Settings", "require_transport_arrival_confirmation", 0)

	def test_arrival_confirmation_does_not_change_occupancy(self):
		frappe.db.set_single_value("Healthcare Settings", "require_transport_arrival_confirmation", 1)
		ip = self._admitted_record()
		occupancy_before = tuple((row.service_unit, row.left) for row in ip.inpatient_occupancies)
		bed_status_before = frappe.db.get_value("Healthcare Service Unit", self.ward_bed, "occupancy_status")

		request = create_transport_request(
			ip.name,
			self.ward_bed,
			self.ot_unit,
			movement_context=MOVEMENT_TRANSFER,
		)
		complete_transport(request.name)
		confirm_transport_arrival(request.name)

		ip.reload()
		self.assertEqual(
			occupancy_before, tuple((row.service_unit, row.left) for row in ip.inpatient_occupancies)
		)
		self.assertEqual(
			bed_status_before,
			frappe.db.get_value("Healthcare Service Unit", self.ward_bed, "occupancy_status"),
		)
		frappe.db.set_single_value("Healthcare Settings", "require_transport_arrival_confirmation", 0)

	def test_ward_scoped_nurse_cannot_read_out_of_scope_transport(self):
		from healthcare.tests.test_chart_access import TestChartAccess

		TestChartAccess.make_nurse(self)
		frappe.db.delete("User Permission", {"user": NURSE})
		unrelated_ward = "_Test HSU - Appointments - _TC"
		add_user_permission("Healthcare Service Unit", unrelated_ward, NURSE, ignore_permissions=True)
		frappe.clear_cache(user=NURSE)

		ip = self._admitted_record()
		request = create_transport_request(
			ip.name,
			self.ward_bed,
			self.ot_unit,
			movement_context=MOVEMENT_TRANSFER,
		)

		frappe.set_user(NURSE)
		doc = frappe.get_doc("Patient Transport Request", request.name)
		self.assertRaises(frappe.PermissionError, doc.check_permission, "read")
		self.assertNotIn(
			request.name,
			frappe.get_list("Patient Transport Request", pluck="name"),
		)
		frappe.set_user("Administrator")
		frappe.db.delete("User Permission", {"user": NURSE})

	def test_cancel_transport_does_not_change_occupancy(self):
		ip = self._admitted_record()
		occupancy_before = tuple((row.service_unit, row.left) for row in ip.inpatient_occupancies)
		request = create_transport_request(
			ip.name,
			self.ward_bed,
			self.ot_unit,
			movement_context=MOVEMENT_TRANSFER,
		)
		cancel_transport(request.name, reason="No longer needed")
		ip.reload()
		self.assertEqual(
			occupancy_before, tuple((row.service_unit, row.left) for row in ip.inpatient_occupancies)
		)

	def test_start_transport_does_not_change_occupancy(self):
		ip = self._admitted_record()
		occupancy_before = tuple((row.service_unit, row.left) for row in ip.inpatient_occupancies)
		request = create_transport_request(
			ip.name,
			self.ward_bed,
			self.ot_unit,
			movement_context=MOVEMENT_TRANSFER,
		)
		start_transport(request.name)
		ip.reload()
		self.assertEqual(
			occupancy_before, tuple((row.service_unit, row.left) for row in ip.inpatient_occupancies)
		)

	def test_insert_rejects_same_origin_and_destination(self):
		ip = self._admitted_record()
		doc = frappe.get_doc(
			{
				"doctype": "Patient Transport Request",
				"inpatient_record": ip.name,
				"patient": ip.patient,
				"movement_context": MOVEMENT_TRANSFER,
				"origin_service_unit": self.ward_bed,
				"destination_service_unit": self.ward_bed,
				"status": "Requested",
			}
		)
		self.assertRaises(frappe.ValidationError, doc.insert)

	def test_second_open_transport_is_rejected(self):
		ip = self._admitted_record()
		create_transport_request(
			ip.name,
			self.ward_bed,
			self.ot_unit,
			movement_context=MOVEMENT_TRANSFER,
		)
		self.assertRaises(
			frappe.ValidationError,
			create_transport_request,
			ip.name,
			self.ward_bed,
			self.ot_unit,
			movement_context=MOVEMENT_TRANSFER,
		)

	def test_ward_scoped_nurse_may_start_in_scope_transport(self):
		from healthcare.tests.test_chart_access import TestChartAccess

		TestChartAccess.make_nurse(self)
		frappe.db.delete("User Permission", {"user": NURSE})
		add_user_permission("Healthcare Service Unit", self.ward_bed, NURSE, ignore_permissions=True)
		frappe.clear_cache(user=NURSE)

		ip = self._admitted_record()
		request = create_transport_request(
			ip.name,
			self.ward_bed,
			self.ot_unit,
			movement_context=MOVEMENT_TRANSFER,
		)

		frappe.set_user(NURSE)
		self.assertIn(
			request.name,
			frappe.get_list("Patient Transport Request", pluck="name"),
		)
		start_transport(request.name)
		self.assertEqual(
			STATUS_IN_TRANSIT,
			frappe.db.get_value("Patient Transport Request", request.name, "status"),
		)
		frappe.set_user("Administrator")
		frappe.db.delete("User Permission", {"user": NURSE})

	def test_arrival_policy_field_exists_on_healthcare_settings(self):
		self.assertTrue(
			frappe.get_meta("Healthcare Settings").has_field("require_transport_arrival_confirmation")
		)

	def test_cancel_rejects_non_string_reason(self):
		ip = self._admitted_record()
		request = create_transport_request(
			ip.name,
			self.ward_bed,
			self.ot_unit,
			movement_context=MOVEMENT_TRANSFER,
		)
		self.assertRaises(frappe.ValidationError, cancel_transport, request.name, ["bad"])

	def test_lifecycle_requires_inpatient_write(self):
		ip = self._admitted_record()
		request = create_transport_request(
			ip.name,
			self.ward_bed,
			self.ot_unit,
			movement_context=MOVEMENT_TRANSFER,
		)
		real = frappe.has_permission

		def has_permission(dt=None, ptype="read", *args, **kwargs):
			if (dt, ptype) == ("Inpatient Record", "write"):
				return False
			return real(dt, ptype, *args, **kwargs)

		with patch("frappe.has_permission", has_permission):
			self.assertRaises(frappe.PermissionError, start_transport, request.name)
