# Copyright (c) 2025, Tacten and contributors

import frappe

from healthcare.healthcare.api.bed_board import get_bed_board
from healthcare.healthcare.bed_management.bed_block import (
	assert_bed_available_for_reservation,
	block_bed,
	build_bed_management_toolbars,
	get_bed_management_toolbar,
	unblock_bed,
)
from healthcare.healthcare.bed_management.operational_readiness import (
	BLOCKED,
	CLEANING,
	VACANT,
	assert_bed_unoccupied_for_operational_hold,
)
from healthcare.healthcare.doctype.healthcare_service_unit.test_healthcare_service_unit import create_beds
from healthcare.healthcare.doctype.inpatient_record.inpatient_record import admit_patient, discharge_patient
from healthcare.healthcare.doctype.inpatient_record.test_inpatient_record import create_inpatient
from healthcare.tests.test_chart_access import NURSE
from healthcare.tests.utils import HealthcareTestSuite


class TestBedBlock(HealthcareTestSuite):
	_patient_sequence = 0

	@classmethod
	def _create_test_patient(cls) -> str:
		TestBedBlock._patient_sequence += 1
		first_name = f"_Test Block Patient {TestBedBlock._patient_sequence}-{frappe.generate_hash(length=6)}"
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

	def test_block_and_unblock_record_audit_history(self):
		bed = create_beds("_Test Block Audit")[0]
		block_bed(bed.name, "Isolation precaution")
		self.assertEqual(
			frappe.db.get_value("Healthcare Service Unit", bed.name, "operational_readiness"), BLOCKED
		)
		history = frappe.get_all(
			"Bed Operational Status History",
			filters={"service_unit": bed.name, "to_state": BLOCKED},
			pluck="reason",
		)
		self.assertEqual(history, ["Isolation precaution"])

		unblock_bed(bed.name, "Precaution lifted")
		self.assertEqual(
			frappe.db.get_value("Healthcare Service Unit", bed.name, "operational_readiness"), VACANT
		)

	def test_block_rejects_physically_occupied_bed(self):
		bed = create_beds("_Test Block Occupied")[0]
		patient = self._create_test_patient()
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed.name, frappe.utils.now_datetime())

		with self.assertRaises(frappe.ValidationError):
			assert_bed_unoccupied_for_operational_hold(bed.name)
		with self.assertRaises(frappe.ValidationError):
			block_bed(bed.name, "Should not block while occupied")

		toolbar = get_bed_management_toolbar(bed.name)
		self.assertEqual(toolbar["block_bed"], 0)
		self.assertEqual(toolbar["start_maintenance"], 0)

	def test_discharge_after_legacy_blocked_state_enters_cleaning(self):
		frappe.db.set_single_value("Healthcare Settings", "bed_post_discharge_cleaning_required", 1)
		frappe.db.set_single_value("Healthcare Settings", "allow_discharge_despite_unbilled_services", 1)
		bed = create_beds("_Test Discharge From Blocked")[0]
		patient = self._create_test_patient()
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed.name, frappe.utils.now_datetime())
		# Legacy inconsistent state: blocked while patient still in bed.
		frappe.db.set_value("Healthcare Service Unit", bed.name, "operational_readiness", BLOCKED)

		discharge_patient(ip_record)
		self.assertEqual(
			frappe.db.get_value("Healthcare Service Unit", bed.name, "operational_readiness"), CLEANING
		)

	def test_block_rejects_invalid_source_state(self):
		bed = create_beds("_Test Block Invalid")[0]
		bed.operational_readiness = CLEANING
		bed.save()
		with self.assertRaises(frappe.ValidationError):
			block_bed(bed.name, "Should not work")

	def test_reservation_assert_rejects_blocked_bed(self):
		bed = create_beds("_Test Reserve Blocked")[0]
		block_bed(bed.name, "Hold")
		with self.assertRaises(frappe.ValidationError):
			assert_bed_available_for_reservation(bed.name)

	def test_admit_hides_block_reason_from_unauthorised_user(self):
		bed = create_beds("_Test Block PHI Msg")[0]
		block_bed(bed.name, "Secret clinical hold detail")

		user = "test_physician_block_msg@example.com"
		if not frappe.db.exists("User", user):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": user,
					"first_name": "Test",
					"send_welcome_email": 0,
					"roles": [{"role": "Physician"}],
				}
			).insert(ignore_permissions=True)

		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)

		self.addCleanup(frappe.set_user, "Administrator")
		frappe.set_user(user)
		with self.assertRaises(frappe.ValidationError) as err:
			admit_patient(ip_record, bed.name, frappe.utils.now_datetime())
		self.assertNotIn("Secret clinical hold detail", str(err.exception))

	def test_board_shows_block_reason_for_administrator(self):
		beds = create_beds("_Test Board Block Reason", count=1)
		bed = beds[0]
		ward = bed.parent_healthcare_service_unit
		block_bed(bed.name, "Visible on board")
		frappe.set_user("Administrator")
		data = get_bed_board(ward)
		row = next(r for r in data["beds"] if r["service_unit"] == bed.name)
		self.assertEqual(row["block_reason"], "Visible on board")

	def test_bulk_toolbar_matches_single_bed_api(self):
		bed = create_beds("_Test Bulk Toolbar")[0]
		row = {
			"name": bed.name,
			"inpatient_occupancy": 1,
			"is_group": 0,
			"operational_readiness": bed.operational_readiness,
			"occupancy_status": bed.occupancy_status,
		}
		bulk = build_bed_management_toolbars([row])[bed.name]
		single = get_bed_management_toolbar(bed.name)
		self.assertEqual(bulk, single)

	def test_ward_nurse_may_block_assigned_bed(self):
		from frappe.permissions import add_user_permission

		from healthcare.tests.test_chart_access import TestChartAccess

		TestChartAccess.make_nurse(self)
		bed = create_beds("_Test Nurse Block")[0]
		add_user_permission("Healthcare Service Unit", bed.parent_healthcare_service_unit, NURSE)
		frappe.clear_cache(user=NURSE)
		frappe.set_user(NURSE)
		toolbar = get_bed_management_toolbar(bed.name)
		self.assertEqual(toolbar["operational_readiness"], VACANT)
		self.assertEqual(toolbar["block_bed"], 1)
		block_bed(bed.name, "Temporary closure")
		self.assertEqual(
			frappe.db.get_value("Healthcare Service Unit", bed.name, "operational_readiness"), BLOCKED
		)
		frappe.set_user("Administrator")

	def test_nurse_without_ward_assignment_cannot_block(self):
		from healthcare.tests.test_chart_access import TestChartAccess

		TestChartAccess.make_nurse(self)
		bed = create_beds("_Test Nurse No Ward")[0]
		frappe.clear_cache(user=NURSE)
		frappe.set_user(NURSE)
		toolbar = get_bed_management_toolbar(bed.name)
		self.assertEqual(toolbar["block_bed"], 0)
		with self.assertRaises(frappe.PermissionError):
			block_bed(bed.name, "Should fail")
		frappe.set_user("Administrator")
