# Copyright (c) 2025, Tacten and contributors

import frappe
from frappe.exceptions import ValidationError
from frappe.utils import now_datetime

from healthcare.healthcare.api.bed_board import get_bed_board, resolve_board_ward
from healthcare.healthcare.bed_management.discharge_barriers import (
	DischargeBarrierError,
	collect_discharge_barriers,
	enforce_discharge_barriers,
)
from healthcare.healthcare.bed_management.operational_readiness import CLEANING, VACANT
from healthcare.healthcare.doctype.healthcare_service_unit.test_healthcare_service_unit import create_beds
from healthcare.healthcare.doctype.inpatient_record.inpatient_record import (
	admit_patient,
	discharge_patient,
	schedule_discharge,
	transfer_patient,
)
from healthcare.healthcare.doctype.inpatient_record.test_inpatient_record import (
	create_inpatient,
	create_pending_service_request,
)
from healthcare.healthcare.doctype.nursing_task.nursing_task import NursingTask
from healthcare.healthcare.doctype.nursing_task.test_nursing_task import start_nusing_tasks
from healthcare.tests.utils import HealthcareTestSuite


class TestDischargeBarriers(HealthcareTestSuite):
	def setUp(self):
		frappe.db.set_single_value("Healthcare Settings", "allow_discharge_despite_unbilled_services", 1)
		frappe.db.set_single_value(
			"Healthcare Settings", "allow_discharge_despite_pending_healthcare_services", 1
		)
		frappe.db.set_single_value("Healthcare Settings", "validate_nursing_checklists", 0)
		frappe.db.set_single_value("Healthcare Settings", "discharge_barrier_patient_at_procedure", 1)
		frappe.db.set_single_value("Healthcare Settings", "bed_post_discharge_cleaning_required", 1)
		frappe.clear_cache(doctype="Healthcare Settings")

	def test_schedule_discharge_keeps_bed_occupied(self):
		bed = create_beds("_Test Dsch Barrier Sched")[0]
		bed.operational_readiness = VACANT
		bed.save(ignore_permissions=True)

		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed.name, now_datetime())

		schedule_discharge(frappe.as_json({"patient": patient}))
		ip_record.reload()

		self.assertEqual("Discharge Scheduled", ip_record.status)
		self.assertEqual(
			"Occupied", frappe.db.get_value("Healthcare Service Unit", bed.name, "occupancy_status")
		)
		self.assertEqual(
			VACANT, frappe.db.get_value("Healthcare Service Unit", bed.name, "operational_readiness")
		)

	def test_completed_discharge_enters_cleaning_after_checkout(self):
		bed = create_beds("_Test Dsch Barrier Done")[0]
		bed.operational_readiness = VACANT
		bed.save(ignore_permissions=True)

		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed.name, now_datetime())
		schedule_discharge(frappe.as_json({"patient": patient}))

		discharge_patient(ip_record)

		self.assertEqual(
			"Vacant", frappe.db.get_value("Healthcare Service Unit", bed.name, "occupancy_status")
		)
		self.assertEqual(
			CLEANING, frappe.db.get_value("Healthcare Service Unit", bed.name, "operational_readiness")
		)

	def test_procedure_location_blocks_discharge(self):
		home = create_beds("_Test Dsch Barrier Home")[0]
		ot_type = frappe.get_doc(
			{
				"doctype": "Healthcare Service Unit Type",
				"service_unit_type": "_Test OT Dsch Barrier",
				"inpatient_occupancy": 1,
				"is_ot": 1,
				"allow_appointments": 0,
			}
		).insert(ignore_permissions=True)
		proc = create_beds("_Test Dsch Barrier OT", count=1, service_unit_type=ot_type.name)[0]
		for bed in (home, proc):
			bed.operational_readiness = VACANT
			bed.save(ignore_permissions=True)

		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, home.name, now_datetime())
		transfer_patient(ip_record, proc.name, now_datetime(), txred=1)

		with self.assertRaises(DischargeBarrierError):
			enforce_discharge_barriers(ip_record)
		self.assertTrue(any(b.code == "patient_at_procedure" for b in collect_discharge_barriers(ip_record)))

	def test_bed_board_shows_discharge_scheduled(self):
		bed = create_beds("_Test Dsch Barrier Board")[0]
		bed.operational_readiness = VACANT
		bed.save(ignore_permissions=True)
		ward = resolve_board_ward(bed.name)

		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed.name, now_datetime())
		schedule_discharge(frappe.as_json({"patient": patient}))

		rows = {row["service_unit"]: row for row in get_bed_board(ward)["beds"]}
		self.assertTrue(rows[bed.name]["occupancy"]["discharge_scheduled"])

	def test_unbilled_services_barrier_blocks_discharge(self):
		frappe.db.set_single_value("Healthcare Settings", "allow_discharge_despite_unbilled_services", 0)
		frappe.db.set_single_value("Healthcare Settings", "automatically_generate_billable", 0)
		frappe.clear_cache(doctype="Healthcare Settings")

		bed = create_beds("_Test Dsch Barrier Unbilled")[0]
		bed.operational_readiness = VACANT
		bed.save(ignore_permissions=True)

		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed.name, now_datetime())
		schedule_discharge(frappe.as_json({"patient": patient}))
		ip_record.reload()

		with self.assertRaises(ValidationError):
			discharge_patient(ip_record)
		self.assertTrue(any(b.code == "unbilled_services" for b in collect_discharge_barriers(ip_record)))

	def test_pending_service_requests_barrier_blocks_discharge(self):
		frappe.db.set_single_value(
			"Healthcare Settings", "allow_discharge_despite_pending_healthcare_services", 0
		)
		frappe.db.set_single_value("Healthcare Settings", "discharge_barrier_patient_at_procedure", 0)
		frappe.clear_cache(doctype="Healthcare Settings")

		bed = create_beds("_Test Dsch Barrier Pending")[0]
		bed.operational_readiness = VACANT
		bed.save(ignore_permissions=True)

		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed.name, now_datetime())
		create_pending_service_request(ip_record)
		schedule_discharge(frappe.as_json({"patient": patient}))
		ip_record.reload()

		with self.assertRaises(ValidationError):
			discharge_patient(ip_record)
		self.assertTrue(
			any(b.code == "pending_service_requests" for b in collect_discharge_barriers(ip_record))
		)

	def test_mandatory_nursing_tasks_barrier_blocks_discharge(self):
		frappe.db.set_single_value("Healthcare Settings", "validate_nursing_checklists", 1)
		frappe.db.set_single_value("Healthcare Settings", "discharge_barrier_patient_at_procedure", 0)
		frappe.clear_cache(doctype="Healthcare Settings")

		template_name = frappe.get_test_records("Nursing Checklist Template")[1]["name"]
		bed = create_beds("_Test Dsch Barrier Nursing")[0]
		bed.operational_readiness = VACANT
		bed.save(ignore_permissions=True)

		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.discharge_nursing_checklist_template = template_name
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed.name, now_datetime())
		NursingTask.create_nursing_tasks_from_template(
			ip_record.discharge_nursing_checklist_template, ip_record, start_time=now_datetime()
		)
		start_nusing_tasks(ip_record)
		schedule_discharge(frappe.as_json({"patient": patient}))
		ip_record.reload()

		with self.assertRaises(ValidationError):
			discharge_patient(ip_record)
		self.assertTrue(
			any(b.code == "mandatory_nursing_tasks" for b in collect_discharge_barriers(ip_record))
		)

	def test_authorised_override_records_audit(self):
		bed = create_beds("_Test Dsch Barrier Override")[0]
		bed.operational_readiness = VACANT
		bed.save(ignore_permissions=True)

		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed.name, now_datetime())
		schedule_discharge(frappe.as_json({"patient": patient}))
		ip_record.reload()

		frappe.db.set_single_value("Healthcare Settings", "allow_discharge_despite_unbilled_services", 0)
		frappe.db.set_single_value("Healthcare Settings", "automatically_generate_billable", 0)
		frappe.clear_cache(doctype="Healthcare Settings")

		discharge_patient(ip_record, discharge_barrier_override_reason="Night supervisor approved")

		self.assertTrue(
			frappe.db.exists(
				"Bed Allocation Audit",
				{
					"inpatient_record": ip_record.name,
					"action": "Discharge Barrier Override",
					"override_reason": "Night supervisor approved",
				},
			)
		)
