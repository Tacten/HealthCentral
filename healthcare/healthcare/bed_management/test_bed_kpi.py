# Copyright (c) 2025, Tacten and contributors

import frappe
from frappe.utils import add_to_date, now_datetime

from healthcare.healthcare.bed_management.bed_kpi import (
	build_kpi_summary,
	compute_bed_occupancy_rate,
	compute_cleaning_durations_hours,
	compute_downtime_durations_hours,
	compute_turnaround_durations_hours,
	count_reservation_starts_in_period,
)
from healthcare.healthcare.bed_management.operational_readiness import (
	CLEANING,
	MAINTENANCE,
	READY,
	RESERVED,
	VACANT,
	transition_operational_readiness,
)
from healthcare.healthcare.doctype.healthcare_service_unit.test_healthcare_service_unit import create_beds
from healthcare.healthcare.doctype.inpatient_record.inpatient_record import admit_patient
from healthcare.healthcare.doctype.inpatient_record.test_inpatient_record import create_inpatient
from healthcare.tests.utils import HealthcareTestSuite


def _completed_housekeeping_cleaning(bed: str, started, ended) -> None:
	doc = frappe.get_doc(
		{
			"doctype": "Bed Housekeeping Task",
			"service_unit": bed,
			"task_type": "Post-Discharge Cleaning",
			"status": "Completed",
			"requested_on": started,
			"cleaning_started_on": started,
			"cleaning_ended_on": ended,
			"completed_on": ended,
		}
	)
	doc.flags.via_housekeeping_lifecycle = True
	doc.insert(ignore_permissions=True)


class TestBedKPI(HealthcareTestSuite):
	def test_occupancy_rate_uses_physical_occupancy_not_hsu_occupancy_status(self):
		bed = create_beds("_Test KPI Phys Occ")[0].name
		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed, now_datetime())
		frappe.db.set_value("Healthcare Service Unit", bed, "occupancy_status", "Vacant")

		summary = compute_bed_occupancy_rate([bed])
		self.assertEqual(1, summary["occupied_beds"])
		self.assertEqual(100.0, summary["bed_occupancy_rate"])

	def test_occupancy_rate_hand_count(self):
		beds = [b.name for b in create_beds("_Test KPI Occ A", qty=2)]
		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, beds[0], now_datetime())

		summary = compute_bed_occupancy_rate(beds)
		self.assertEqual(2, summary["total_beds"])
		self.assertEqual(1, summary["occupied_beds"])
		self.assertEqual(50.0, summary["bed_occupancy_rate"])

	def test_zero_turnaround_when_bed_already_ready_at_checkout(self):
		bed = create_beds("_Test KPI Zero Turnaround")[0].name
		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		checkout = add_to_date(now_datetime(), hours=-5)
		admit_patient(ip_record, bed, add_to_date(checkout, hours=-10))
		occupancy_name = frappe.db.get_value(
			"Inpatient Occupancy",
			{"parent": ip_record.name, "service_unit": bed, "left": 0},
			"name",
		)
		frappe.db.set_value(
			"Inpatient Occupancy",
			occupancy_name,
			{"left": 1, "check_out": checkout},
		)
		frappe.get_doc(
			{
				"doctype": "Bed Operational Status History",
				"service_unit": bed,
				"from_state": CLEANING,
				"to_state": READY,
				"changed_on": add_to_date(checkout, hours=-1),
			}
		).insert(ignore_permissions=True)

		from_date = add_to_date(now_datetime(), days=-2)
		to_date = now_datetime()
		turnarounds = compute_turnaround_durations_hours([bed], from_date, to_date)
		self.assertEqual([0.0], turnarounds)

	def test_cleaning_duration_excludes_maintenance_detour(self):
		bed = create_beds("_Test KPI Cleaning Detour")[0].name
		cleaning_start = add_to_date(now_datetime(), hours=-12)
		maintenance_start = add_to_date(cleaning_start, hours=2)
		ready_at = add_to_date(maintenance_start, hours=3)
		for from_state, to_state, changed_on in (
			(VACANT, CLEANING, cleaning_start),
			(CLEANING, MAINTENANCE, maintenance_start),
			(MAINTENANCE, READY, ready_at),
		):
			frappe.get_doc(
				{
					"doctype": "Bed Operational Status History",
					"service_unit": bed,
					"from_state": from_state,
					"to_state": to_state,
					"changed_on": changed_on,
				}
			).insert(ignore_permissions=True)

		from_date = add_to_date(now_datetime(), days=-2)
		cleanings = compute_cleaning_durations_hours([bed], from_date, now_datetime())
		self.assertEqual([], cleanings)

	def test_cleaning_duration_uses_housekeeping_timestamps_not_waiting(self):
		bed = create_beds("_Test KPI HK Cleaning")[0].name
		cleaning_entered = add_to_date(now_datetime(), hours=-8)
		cleaning_start = add_to_date(cleaning_entered, hours=3)
		cleaning_end = add_to_date(cleaning_start, hours=2)
		_completed_housekeeping_cleaning(bed, cleaning_start, cleaning_end)
		frappe.get_doc(
			{
				"doctype": "Bed Operational Status History",
				"service_unit": bed,
				"from_state": VACANT,
				"to_state": CLEANING,
				"changed_on": cleaning_entered,
			}
		).insert(ignore_permissions=True)

		from_date = add_to_date(now_datetime(), days=-2)
		cleanings = compute_cleaning_durations_hours([bed], from_date, now_datetime())
		self.assertEqual([2.0], cleanings)

	def test_turnaround_and_cleaning_duration_differ(self):
		bed = create_beds("_Test KPI Turnaround")[0].name
		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed, add_to_date(now_datetime(), hours=-30))

		checkout = add_to_date(now_datetime(), hours=-10)
		cleaning_start = add_to_date(checkout, hours=1)
		cleaning_end = add_to_date(cleaning_start, hours=2)
		ready_at = add_to_date(cleaning_end, hours=1)

		occupancy_name = frappe.db.get_value(
			"Inpatient Occupancy",
			{"parent": ip_record.name, "service_unit": bed, "left": 0},
			"name",
		)
		frappe.db.set_value(
			"Inpatient Occupancy",
			occupancy_name,
			{"left": 1, "check_out": checkout},
		)

		for from_state, to_state, changed_on in (
			(VACANT, CLEANING, cleaning_start),
			(CLEANING, READY, cleaning_end),
			(READY, VACANT, ready_at),
		):
			frappe.get_doc(
				{
					"doctype": "Bed Operational Status History",
					"service_unit": bed,
					"from_state": from_state,
					"to_state": to_state,
					"changed_on": changed_on,
				}
			).insert(ignore_permissions=True)
		_completed_housekeeping_cleaning(bed, cleaning_start, cleaning_end)

		from_date = add_to_date(now_datetime(), days=-2)
		to_date = now_datetime()
		turnarounds = compute_turnaround_durations_hours([bed], from_date, to_date)
		cleanings = compute_cleaning_durations_hours([bed], from_date, to_date)

		self.assertEqual([3.0], turnarounds)
		self.assertEqual([2.0], cleanings)
		self.assertNotEqual(turnarounds[0], cleanings[0])

	def test_build_kpi_summary_includes_metric_fields(self):
		beds = [create_beds("_Test KPI Summary")[0].name]
		summary = build_kpi_summary(beds, None, None)
		self.assertIn("bed_occupancy_rate", summary)
		self.assertIn("avg_bed_turnaround_hours", summary)
		self.assertIn("avg_cleaning_duration_hours", summary)
		self.assertIn("reservation_episode_count", summary)

	def test_downtime_duration_until_vacant_or_ready(self):
		bed = create_beds("_Test KPI Downtime")[0].name
		start = add_to_date(now_datetime(), hours=-8)
		end = add_to_date(start, hours=3)
		for from_state, to_state, changed_on in (
			(VACANT, MAINTENANCE, start),
			(MAINTENANCE, VACANT, end),
		):
			frappe.get_doc(
				{
					"doctype": "Bed Operational Status History",
					"service_unit": bed,
					"from_state": from_state,
					"to_state": to_state,
					"changed_on": changed_on,
				}
			).insert(ignore_permissions=True)

		from_date = add_to_date(now_datetime(), days=-2)
		durations = compute_downtime_durations_hours([bed], from_date, now_datetime())
		self.assertEqual([3.0], durations)

	def test_reservation_start_count_uses_entry_timestamp(self):
		bed = create_beds("_Test KPI Res Start")[0].name
		started = add_to_date(now_datetime(), hours=-6)
		ended = add_to_date(started, hours=1)
		for from_state, to_state, changed_on in (
			(VACANT, RESERVED, started),
			(RESERVED, VACANT, ended),
		):
			frappe.get_doc(
				{
					"doctype": "Bed Operational Status History",
					"service_unit": bed,
					"from_state": from_state,
					"to_state": to_state,
					"changed_on": changed_on,
				}
			).insert(ignore_permissions=True)

		from_date = add_to_date(now_datetime(), hours=-12)
		to_date = add_to_date(now_datetime(), hours=-4)
		self.assertEqual(1, count_reservation_starts_in_period([bed], from_date, to_date))

	def test_transition_to_reserved_counts_reservation_episode(self):
		bed = create_beds("_Test KPI Reserve")[0]
		frappe.set_user("Administrator")
		transition_operational_readiness(bed.name, RESERVED, reason="Hold for admission")
		transition_operational_readiness(bed.name, VACANT, reason="Released")
		from_date = add_to_date(now_datetime(), days=-1)
		summary = build_kpi_summary([bed.name], from_date, now_datetime())
		self.assertGreaterEqual(summary["reservation_episode_count"], 1)
