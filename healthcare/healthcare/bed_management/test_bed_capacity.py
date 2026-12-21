# Copyright (c) 2025, Tacten and contributors

from unittest.mock import patch

import frappe
from frappe.permissions import add_user_permission
from frappe.utils import add_to_date, get_datetime, getdate, now_datetime

from healthcare.healthcare.bed_management.bed_capacity import (
	THRESHOLD_CRITICAL,
	THRESHOLD_OK,
	THRESHOLD_WARNING,
	CapacityThresholds,
	_pending_admissions_count,
	_pending_discharges_in_scope,
	basic_capacity_projection,
	build_capacity_planning,
	classify_occupancy_rate,
	daily_occupancy_rates,
	get_capacity_thresholds,
	identify_peak_periods,
	ward_capacity_summaries,
)
from healthcare.healthcare.bed_management.bed_kpi import (
	compute_bed_occupancy_rate,
	load_inpatient_occupancy_intervals,
	physically_occupied_bed_names_at,
)
from healthcare.healthcare.bed_management.ward_report_scope import beds_in_ward_subtree
from healthcare.healthcare.doctype.healthcare_service_unit.test_healthcare_service_unit import create_beds
from healthcare.healthcare.doctype.inpatient_record.inpatient_record import admit_patient
from healthcare.healthcare.doctype.inpatient_record.test_inpatient_record import create_inpatient
from healthcare.healthcare.report.bed_capacity_planning.bed_capacity_planning import execute
from healthcare.tests.test_chart_access import NURSE, TestChartAccess
from healthcare.tests.test_ward_scope import OTHER_WARD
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

	def test_daily_trend_matches_bm_e13_point_in_time(self):
		bed = create_beds("_Test Cap EOD")[0].name
		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed, now_datetime())
		today = getdate()
		moment = get_datetime(f"{today} 23:59:59")
		eod_count = len(physically_occupied_bed_names_at([bed], moment))
		point_summary = compute_bed_occupancy_rate([bed])
		self.assertEqual(point_summary["occupied_beds"], eod_count)
		rows = daily_occupancy_rates([bed], today, today)
		self.assertEqual(eod_count, rows[0]["occupied_beds"])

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

	def test_hospital_summary_matches_ward_scope(self):
		ward = "_Test Cap Hospital Ward"
		create_beds(ward, count=2)
		plan = build_capacity_planning(ward=ward, company="_Test Company")
		summary = plan["hospital_summary"]
		self.assertEqual(2, summary["total_beds"])
		self.assertEqual(2, len(plan["beds"]))

	def test_build_capacity_planning_respects_ward_scope(self):
		ward = "_Test Cap Scope A"
		create_beds(ward, count=1)
		create_beds("_Test Cap Scope Other", count=1)
		allowed = beds_in_ward_subtree(ward)
		plan = build_capacity_planning(ward=ward)
		self.assertTrue(plan["beds"])
		self.assertTrue(all(bed in allowed for bed in plan["beds"]))

	def test_build_capacity_planning_excludes_beds_outside_nurse_ward(self):
		TestChartAccess.make_nurse(self)
		out_bed = create_beds("_Test Cap Nurse Out")[0].name
		add_user_permission("Healthcare Service Unit", OTHER_WARD, NURSE, ignore_permissions=True)
		frappe.clear_cache(user=NURSE)
		plan = build_capacity_planning(user=NURSE)
		frappe.set_user("Administrator")
		frappe.db.delete("User Permission", {"user": NURSE})
		self.assertNotIn(out_bed, plan["beds"])

	def test_daily_trend_loads_intervals_once(self):
		bed = create_beds("_Test Cap Interval Once")[0].name
		today = getdate()
		from_date = add_to_date(today, days=-2)
		original_loader = load_inpatient_occupancy_intervals
		call_count = {"n": 0}

		def counting_loader(beds, **kwargs):
			call_count["n"] += 1
			return original_loader(beds, **kwargs)

		with patch(
			"healthcare.healthcare.bed_management.bed_capacity.load_inpatient_occupancy_intervals",
			counting_loader,
		):
			rows = daily_occupancy_rates([bed], from_date, today)
		self.assertEqual(3, len(rows))
		self.assertEqual(1, call_count["n"])

	def test_pending_discharges_include_missing_expected_discharge(self):
		bed = create_beds("_Test Cap Disch No Date")[0].name
		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.expected_length_of_stay = 0
		ip_record.save(ignore_permissions=True)
		admit_patient(ip_record, bed, now_datetime())
		ip_record.status = "Discharge Scheduled"
		ip_record.expected_discharge = None
		ip_record.save(ignore_permissions=True)
		horizon = add_to_date(getdate(), days=7)
		self.assertEqual(1, _pending_discharges_in_scope([bed], getdate(horizon)))

	def test_get_capacity_thresholds_allows_zero_warning(self):
		settings = frappe.get_single("Healthcare Settings")
		original_warning = settings.bed_capacity_warning_threshold
		original_critical = settings.bed_capacity_critical_threshold
		try:
			settings.bed_capacity_warning_threshold = 0
			settings.bed_capacity_critical_threshold = 50
			settings.save(ignore_permissions=True)
			thresholds = get_capacity_thresholds()
			self.assertEqual(0, thresholds.warning)
			self.assertEqual(50, thresholds.critical)
		finally:
			settings.bed_capacity_warning_threshold = original_warning
			settings.bed_capacity_critical_threshold = original_critical
			settings.save(ignore_permissions=True)

	def test_pending_admissions_zero_without_scoped_beds(self):
		horizon = add_to_date(getdate(), days=7)
		self.assertEqual(0, _pending_admissions_count(None, getdate(horizon), []))

	def test_pending_admissions_use_intended_arrival_date(self):
		beds = [create_beds("_Test Cap Adm Date")[0].name]
		patient = frappe.get_list("Patient", pluck="name")[0]
		ip_record = create_inpatient(patient)
		ip_record.status = "Admission Scheduled"
		arrival = add_to_date(getdate(), days=1)
		far_schedule = add_to_date(getdate(), days=30)
		ip_record.scheduled_date = far_schedule
		ip_record.admission_ordered_for = arrival
		ip_record.admission_service_unit_type = "_Test Service Unit Type - Occupancy"
		ip_record.expected_discharge = add_to_date(far_schedule, days=5)
		ip_record.discharge_ordered_date = ip_record.expected_discharge
		ip_record.save(ignore_permissions=True)
		horizon = add_to_date(getdate(), days=7)
		self.assertEqual(1, _pending_admissions_count(None, getdate(horizon), beds))

	def test_pending_admissions_ignore_scheduled_date_outside_horizon(self):
		beds = [create_beds("_Test Cap Adm Sched Far")[0].name]
		patient = frappe.get_list("Patient", pluck="name")[1]
		ip_record = create_inpatient(patient)
		ip_record.status = "Admission Scheduled"
		far_schedule = add_to_date(getdate(), days=30)
		ip_record.scheduled_date = far_schedule
		ip_record.admission_ordered_for = None
		ip_record.admission_service_unit_type = "_Test Service Unit Type - Occupancy"
		ip_record.expected_discharge = add_to_date(far_schedule, days=5)
		ip_record.discharge_ordered_date = ip_record.expected_discharge
		ip_record.save(ignore_permissions=True)
		horizon = add_to_date(getdate(), days=7)
		self.assertEqual(0, _pending_admissions_count(None, getdate(horizon), beds))

	def test_healthcare_settings_save_when_thresholds_unset(self):
		settings = frappe.get_single("Healthcare Settings")
		original_warning = settings.bed_capacity_warning_threshold
		original_critical = settings.bed_capacity_critical_threshold
		try:
			settings.bed_capacity_warning_threshold = None
			settings.bed_capacity_critical_threshold = None
			settings.save(ignore_permissions=True)
		finally:
			settings.bed_capacity_warning_threshold = original_warning
			settings.bed_capacity_critical_threshold = original_critical
			settings.save(ignore_permissions=True)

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
