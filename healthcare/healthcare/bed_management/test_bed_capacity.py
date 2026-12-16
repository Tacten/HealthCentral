# Copyright (c) 2025, Tacten and contributors

import frappe
from frappe.utils import add_to_date, getdate, now_datetime

from healthcare.healthcare.bed_management.bed_capacity import (
	THRESHOLD_CRITICAL,
	THRESHOLD_OK,
	THRESHOLD_WARNING,
	CapacityThresholds,
	basic_capacity_projection,
	build_capacity_planning,
	classify_occupancy_rate,
	daily_occupancy_rates,
	identify_peak_periods,
	ward_capacity_summaries,
)
from healthcare.healthcare.doctype.healthcare_service_unit.test_healthcare_service_unit import create_beds
from healthcare.healthcare.doctype.inpatient_record.inpatient_record import admit_patient
from healthcare.healthcare.doctype.inpatient_record.test_inpatient_record import create_inpatient
from healthcare.healthcare.report.bed_capacity_planning.bed_capacity_planning import execute
from healthcare.tests.utils import HealthcareTestSuite


class TestBedCapacity(HealthcareTestSuite):
	def test_classify_occupancy_against_thresholds(self):
		thresholds = CapacityThresholds(warning=85, critical=95)
		self.assertEqual(THRESHOLD_OK, classify_occupancy_rate(84.9, thresholds))
		self.assertEqual(THRESHOLD_WARNING, classify_occupancy_rate(85.0, thresholds))
		self.assertEqual(THRESHOLD_CRITICAL, classify_occupancy_rate(95.0, thresholds))

	def test_ward_summary_uses_physical_occupancy(self):
		beds = [b.name for b in create_beds("_Test Cap Ward", count=2)]
		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, beds[0], now_datetime())

		summaries = ward_capacity_summaries(beds)
		self.assertEqual(1, len(summaries))
		self.assertEqual(2, summaries[0]["total_beds"])
		self.assertEqual(1, summaries[0]["occupied_beds"])
		self.assertEqual(50.0, summaries[0]["occupancy_rate"])

	def test_daily_trend_end_of_day_occupancy(self):
		bed = create_beds("_Test Cap Daily")[0].name
		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed, now_datetime())
		today = getdate()
		rows = daily_occupancy_rates([bed], today, today)
		self.assertEqual(1, len(rows))
		self.assertEqual(1, rows[0]["occupied_beds"])
		self.assertEqual(100.0, rows[0]["occupancy_rate"])

	def test_peak_periods_group_contiguous_peak_days(self):
		daily = [
			{"period_date": "2026-01-01", "occupancy_rate": 90, "is_peak_day": True},
			{"period_date": "2026-01-02", "occupancy_rate": 88, "is_peak_day": True},
			{"period_date": "2026-01-03", "occupancy_rate": 50, "is_peak_day": False},
			{"period_date": "2026-01-05", "occupancy_rate": 86, "is_peak_day": True},
		]
		peaks = identify_peak_periods(daily)
		self.assertEqual(2, len(peaks))
		self.assertEqual(90, peaks[0]["peak_max_occupancy_rate"])

	def test_projection_states_assumptions(self):
		beds = [create_beds("_Test Cap Proj")[0].name]
		proj = basic_capacity_projection(beds)
		self.assertIn("assumptions", proj)
		self.assertIn("7", proj["assumptions"])
		self.assertIn("threshold_status", proj)
		self.assertIn("capacity_surplus_beds", proj)

	def test_hospital_summary_matches_scoped_beds(self):
		beds = [b.name for b in create_beds("_Test Cap Hospital", count=2)]
		plan = build_capacity_planning()
		summary = plan["hospital_summary"]
		self.assertEqual(summary["total_beds"], len(plan["beds"]))

	def test_build_capacity_planning_respects_ward_scope(self):
		create_beds("_Test Cap Scope A", qty=1)
		plan = build_capacity_planning(ward="_Test Cap Scope A")
		self.assertTrue(plan["beds"])

	def test_healthcare_settings_rejects_invalid_threshold_order(self):
		settings = frappe.get_single("Healthcare Settings")
		original_warning = settings.bed_capacity_warning_threshold
		original_critical = settings.bed_capacity_critical_threshold
		try:
			settings.bed_capacity_warning_threshold = 95
			settings.bed_capacity_critical_threshold = 85
			self.assertRaises(frappe.ValidationError, settings.save)
		finally:
			settings.bed_capacity_warning_threshold = original_warning
			settings.bed_capacity_critical_threshold = original_critical
			settings.save(ignore_permissions=True)


class TestBedCapacityPlanningReport(HealthcareTestSuite):
	def test_report_sections_present(self):
		create_beds("_Test Cap Report")
		today = getdate()
		from_date = add_to_date(today, days=-1)
		_columns, data = execute({"from_date": from_date, "to_date": today})
		sections = {row["section"] for row in data}
		self.assertTrue(any("Ward summary" in str(s) for s in sections))
		self.assertTrue(any("Projection" in str(s) for s in sections))
		self.assertTrue(any("Demand vs capacity" in str(s) for s in sections))
