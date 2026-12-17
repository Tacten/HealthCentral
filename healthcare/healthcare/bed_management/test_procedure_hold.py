# Copyright (c) 2025, Tacten and contributors

import frappe
from frappe.utils import now_datetime

from healthcare.healthcare.bed_management.operational_readiness import (
	CLEANING,
	HELD_FOR_RETURN,
	READY,
	VACANT,
	is_bed_in_open_allocatable_pool,
)
from healthcare.healthcare.doctype.healthcare_service_unit.test_healthcare_service_unit import (
	create_beds,
)
from healthcare.healthcare.doctype.inpatient_record.inpatient_record import (
	admit_patient,
	discharge_patient,
	schedule_discharge,
	transfer_patient,
)
from healthcare.healthcare.doctype.inpatient_record.test_inpatient_record import create_inpatient
from healthcare.tests.utils import HealthcareTestSuite


class TestProcedureHoldAndDischargeReadiness(HealthcareTestSuite):
	def setUp(self):
		frappe.db.set_single_value("Healthcare Settings", "bed_post_discharge_cleaning_required", 1)
		frappe.db.set_single_value("Healthcare Settings", "bed_restrict_allocatable_to_vacant", 0)
		frappe.db.set_single_value("Healthcare Settings", "allow_discharge_despite_unbilled_services", 1)

	def test_procedure_transfer_holds_home_bed(self):
		home_bed = create_beds("_Test Home Proc")[0]
		ot_bed = create_beds("_Test OT Proc")[0]
		for bed in (home_bed, ot_bed):
			bed.operational_readiness = VACANT
			bed.save()

		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, home_bed.name, now_datetime())

		ip_record.reload()
		transfer_patient(ip_record, ot_bed.name, now_datetime(), txred=1)
		ip_record.reload()

		self.assertEqual(
			HELD_FOR_RETURN,
			frappe.db.get_value("Healthcare Service Unit", home_bed.name, "operational_readiness"),
		)
		open_procedure = [
			row for row in ip_record.inpatient_occupancies if not row.left and row.transferred_for_procedure
		]
		open_home = [
			row
			for row in ip_record.inpatient_occupancies
			if not row.left and not row.transferred_for_procedure
		]
		self.assertEqual(1, len(open_procedure))
		self.assertEqual(1, len(open_home))
		self.assertEqual(home_bed.name, open_home[0].service_unit)

	def test_return_to_home_bed_releases_hold(self):
		home_bed = create_beds("_Test Home Return")[0]
		ot_bed = create_beds("_Test OT Return")[0]
		for bed in (home_bed, ot_bed):
			bed.operational_readiness = VACANT
			bed.save()

		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, home_bed.name, now_datetime())
		ip_record.reload()
		transfer_patient(ip_record, ot_bed.name, now_datetime(), txred=1)
		ip_record.reload()
		transfer_patient(ip_record, home_bed.name, now_datetime(), txred=0)
		ip_record.reload()

		self.assertIn(
			frappe.db.get_value("Healthcare Service Unit", home_bed.name, "operational_readiness"),
			(VACANT, READY),
		)
		self.assertFalse(
			any(not row.left and row.transferred_for_procedure for row in ip_record.inpatient_occupancies)
		)

	def test_discharge_with_cleaning_creates_task(self):
		bed = create_beds("_Test Discharge Clean")[0]
		bed.operational_readiness = VACANT
		bed.save()
		frappe.db.set_single_value("Healthcare Settings", "bed_post_discharge_cleaning_required", 1)

		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed.name, now_datetime())
		discharge_patient(ip_record)

		self.assertEqual(
			CLEANING, frappe.db.get_value("Healthcare Service Unit", bed.name, "operational_readiness")
		)
		self.assertTrue(
			frappe.db.exists(
				"Bed Housekeeping Task",
				{"service_unit": bed.name, "status": "Open", "task_type": "Post-Discharge Cleaning"},
			)
		)
		self.assertFalse(is_bed_in_open_allocatable_pool(bed.name))

	def test_discharge_skip_cleaning_moves_to_ready(self):
		bed = create_beds("_Test Discharge Skip")[0]
		bed.operational_readiness = VACANT
		bed.save()
		frappe.db.set_single_value("Healthcare Settings", "bed_post_discharge_cleaning_required", 0)

		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed.name, now_datetime())
		discharge_patient(ip_record)

		self.assertEqual(
			READY, frappe.db.get_value("Healthcare Service Unit", bed.name, "operational_readiness")
		)
		self.assertFalse(
			frappe.db.exists("Bed Housekeeping Task", {"service_unit": bed.name, "status": "Open"})
		)

	def test_discharge_scheduled_does_not_free_bed(self):
		bed = create_beds("_Test Discharge Scheduled")[0]
		bed.operational_readiness = READY
		bed.save()

		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed.name, now_datetime())
		before = frappe.db.get_value("Healthcare Service Unit", bed.name, "operational_readiness")

		schedule_discharge(frappe.as_json({"patient": patient}))

		self.assertEqual(
			before, frappe.db.get_value("Healthcare Service Unit", bed.name, "operational_readiness")
		)
		self.assertEqual(
			"Occupied", frappe.db.get_value("Healthcare Service Unit", bed.name, "occupancy_status")
		)

	def test_procedure_reassignment_releases_home_hold(self):
		home_bed = create_beds("_Test Home Reassign")[0]
		ot_bed = create_beds("_Test OT Reassign")[0]
		new_bed = create_beds("_Test New Ward")[0]
		for bed in (home_bed, ot_bed, new_bed):
			bed.operational_readiness = VACANT
			bed.save()

		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, home_bed.name, now_datetime())
		ip_record.reload()
		transfer_patient(ip_record, ot_bed.name, now_datetime(), txred=1)
		ip_record.reload()
		transfer_patient(ip_record, new_bed.name, now_datetime(), txred=0)
		ip_record.reload()

		self.assertIn(
			frappe.db.get_value("Healthcare Service Unit", home_bed.name, "operational_readiness"),
			(VACANT, READY),
		)
		self.assertEqual(
			"Vacant", frappe.db.get_value("Healthcare Service Unit", home_bed.name, "occupancy_status")
		)
		self.assertTrue(is_bed_in_open_allocatable_pool(home_bed.name))
		self.assertFalse(
			any(
				not row.left and not row.transferred_for_procedure and row.service_unit == home_bed.name
				for row in ip_record.inpatient_occupancies
			)
		)

	def test_return_home_via_inpatient_transfer(self):
		home_bed = create_beds("_Test Home Dialog Return")[0]
		ot_bed = create_beds("_Test OT Dialog Return")[0]
		for bed in (home_bed, ot_bed):
			bed.operational_readiness = VACANT
			bed.save()

		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, home_bed.name, now_datetime())
		ip_record.reload()
		transfer_patient(ip_record, ot_bed.name, now_datetime(), txred=1)
		ip_record.reload()

		ip_record.transfer(home_bed.name, now_datetime(), leave_from=ot_bed.name, txred=0)
		ip_record.reload()

		self.assertNotEqual(
			HELD_FOR_RETURN,
			frappe.db.get_value("Healthcare Service Unit", home_bed.name, "operational_readiness"),
		)
		self.assertFalse(
			any(not row.left and row.transferred_for_procedure for row in ip_record.inpatient_occupancies)
		)

	def test_reassignment_via_inpatient_transfer(self):
		home_bed = create_beds("_Test Home Dialog Reassign")[0]
		ot_bed = create_beds("_Test OT Dialog Reassign")[0]
		new_bed = create_beds("_Test New Dialog Ward")[0]
		for bed in (home_bed, ot_bed, new_bed):
			bed.operational_readiness = VACANT
			bed.save()

		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, home_bed.name, now_datetime())
		ip_record.reload()
		transfer_patient(ip_record, ot_bed.name, now_datetime(), txred=1)
		ip_record.reload()

		ip_record.transfer(new_bed.name, now_datetime(), leave_from=ot_bed.name, txred=0)
		ip_record.reload()

		self.assertIn(
			frappe.db.get_value("Healthcare Service Unit", home_bed.name, "operational_readiness"),
			(VACANT, READY),
		)
		self.assertTrue(is_bed_in_open_allocatable_pool(home_bed.name))

	def test_discharge_at_procedure_cleans_held_home_bed(self):
		home_bed = create_beds("_Test Home Discharge Proc")[0]
		ot_bed = create_beds("_Test OT Discharge Proc")[0]
		for bed in (home_bed, ot_bed):
			bed.operational_readiness = VACANT
			bed.save()

		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, home_bed.name, now_datetime())
		ip_record.reload()
		transfer_patient(ip_record, ot_bed.name, now_datetime(), txred=1)
		discharge_patient(ip_record)

		self.assertEqual(
			CLEANING,
			frappe.db.get_value("Healthcare Service Unit", home_bed.name, "operational_readiness"),
		)
		self.assertTrue(
			frappe.db.exists(
				"Bed Housekeeping Task",
				{"service_unit": home_bed.name, "status": "Open", "task_type": "Post-Discharge Cleaning"},
			)
		)
