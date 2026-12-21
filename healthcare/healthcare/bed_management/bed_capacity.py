# Copyright (c) 2025, Tacten and contributors

"""Capacity planning (BM-E14): trends, ward summaries, thresholds, basic projections."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import frappe
from frappe import _
from frappe.utils import add_to_date, flt, get_datetime, getdate, now_datetime

from healthcare.healthcare.bed_management.bed_kpi import (
	_intervals_by_bed,
	compute_bed_occupancy_rate,
	load_inpatient_occupancy_intervals,
	physically_occupied_bed_names,
	physically_occupied_bed_names_at,
)
from healthcare.healthcare.bed_management.ward_report_scope import (
	active_inpatient_bed_filters,
	get_report_bed_names,
	resolve_board_ward,
)

DEFAULT_WARNING_THRESHOLD = 85.0
DEFAULT_CRITICAL_THRESHOLD = 95.0
PROJECTION_HORIZON_DAYS = 7

THRESHOLD_OK = "OK"
THRESHOLD_WARNING = "Warning"
THRESHOLD_CRITICAL = "Critical"

PROJECTION_ASSUMPTIONS = (
	"Projected occupied beds = current physical occupancy plus admissions scheduled "
	"minus discharges scheduled in the next {days} days (expected_discharge in window when set). "
	"Assumes one bed per scheduled admission without bed assignment; for ward or nursing-scoped "
	"bed subsets, admission counts match admission_service_unit_type to scoped beds. "
	"No transfer effects. Not predictive forecasting (BED-140)."
)

PEAK_PERIOD_HELP = (
	"Peak periods are calendar days where end-of-day physical occupancy rate met or exceeded "
	"the configured warning threshold (Healthcare Settings)."
)

DEMAND_CAPACITY_ROW_HELP = (
	"For Demand vs capacity rows: Total Beds = vacant beds now; Occupied = net scheduled demand "
	"(expected admissions minus expected discharges in the projection window); Balance (beds) = surplus "
	"after demand (negative means shortfall). Discharges without expected_discharge still count when "
	"status is Discharge Scheduled and the patient occupies a scoped bed."
)


@dataclass(frozen=True)
class CapacityThresholds:
	warning: float
	critical: float


def _threshold_percent(fieldname: str, default: float) -> float:
	value = frappe.db.get_single_value("Healthcare Settings", fieldname)
	if value is None:
		return default
	return flt(value)


def get_capacity_thresholds() -> CapacityThresholds:
	return CapacityThresholds(
		warning=_threshold_percent("bed_capacity_warning_threshold", DEFAULT_WARNING_THRESHOLD),
		critical=_threshold_percent("bed_capacity_critical_threshold", DEFAULT_CRITICAL_THRESHOLD),
	)


def classify_occupancy_rate(rate: float, thresholds: CapacityThresholds | None = None) -> str:
	thresholds = thresholds or get_capacity_thresholds()
	if rate >= thresholds.critical:
		return THRESHOLD_CRITICAL
	if rate >= thresholds.warning:
		return THRESHOLD_WARNING
	return THRESHOLD_OK


def display_threshold_status(status: str) -> str:
	return {
		THRESHOLD_OK: _("OK"),
		THRESHOLD_WARNING: _("Warning"),
		THRESHOLD_CRITICAL: _("Critical"),
	}.get(status, status)


def group_beds_by_ward(bed_names: list[str]) -> dict[str, list[str]]:
	by_ward: dict[str, list[str]] = defaultdict(list)
	for bed in bed_names:
		ward = resolve_board_ward(bed) or bed
		by_ward[ward].append(bed)
	return dict(by_ward)


def ward_capacity_summaries(bed_names: list[str]) -> list[dict]:
	if not bed_names:
		return []
	thresholds = get_capacity_thresholds()
	summaries: list[dict] = []
	for ward, beds in sorted(group_beds_by_ward(bed_names).items()):
		occupancy = compute_bed_occupancy_rate(beds)
		rate = flt(occupancy["bed_occupancy_rate"], 2)
		summaries.append(
			{
				"ward": ward,
				"total_beds": occupancy["total_beds"],
				"occupied_beds": occupancy["occupied_beds"],
				"occupancy_rate": rate,
				"threshold_status": classify_occupancy_rate(rate, thresholds),
			}
		)
	return summaries


def daily_occupancy_rates(
	bed_names: list[str],
	from_date: date,
	to_date: date,
) -> list[dict]:
	if not bed_names or from_date > to_date:
		return []
	total = len(bed_names)
	thresholds = get_capacity_thresholds()
	range_start = get_datetime(f"{from_date} 00:00:00")
	range_end = get_datetime(f"{to_date} 23:59:59")
	intervals = load_inpatient_occupancy_intervals(bed_names, from_moment=range_start, to_moment=range_end)
	intervals_by_bed = _intervals_by_bed(intervals)
	rows: list[dict] = []
	day = from_date
	while day <= to_date:
		moment = get_datetime(f"{day} 23:59:59")
		occupied = len(physically_occupied_bed_names_at(bed_names, moment, intervals_by_bed=intervals_by_bed))
		rate = flt(occupied * 100.0 / total, 2) if total else 0.0
		status = classify_occupancy_rate(rate, thresholds)
		rows.append(
			{
				"period_date": day,
				"total_beds": total,
				"occupied_beds": occupied,
				"occupancy_rate": rate,
				"threshold_status": status,
				"is_peak_day": status in (THRESHOLD_WARNING, THRESHOLD_CRITICAL),
			}
		)
		day += timedelta(days=1)
	return rows


def identify_peak_periods(daily_rows: list[dict]) -> list[dict]:
	"""Contiguous peak days at or above warning threshold."""
	if not daily_rows:
		return []
	periods: list[dict] = []
	start: date | None = None
	prev: date | None = None
	max_rate = 0.0

	def close_period() -> None:
		nonlocal start, prev, max_rate
		if start and prev:
			periods.append(
				{
					"peak_from": start,
					"peak_to": prev,
					"peak_max_occupancy_rate": max_rate,
				}
			)
		start = None
		prev = None
		max_rate = 0.0

	for row in daily_rows:
		if not row.get("is_peak_day"):
			close_period()
			continue
		day = getdate(row["period_date"])
		max_rate = max(max_rate, flt(row["occupancy_rate"]))
		if start is None:
			start = day
		prev = day
	close_period()
	return periods


def scoped_capacity_summary(bed_names: list[str]) -> dict:
	if not bed_names:
		return {
			"label": _("Hospital / scoped total"),
			"total_beds": 0,
			"occupied_beds": 0,
			"occupancy_rate": 0.0,
			"threshold_status": THRESHOLD_OK,
		}
	occupancy = compute_bed_occupancy_rate(bed_names)
	rate = flt(occupancy["bed_occupancy_rate"], 2)
	return {
		"label": _("Hospital / scoped total"),
		"total_beds": occupancy["total_beds"],
		"occupied_beds": occupancy["occupied_beds"],
		"occupancy_rate": rate,
		"threshold_status": classify_occupancy_rate(rate),
	}


def _company_inpatient_bed_count(company: str | None) -> int:
	return frappe.db.count("Healthcare Service Unit", active_inpatient_bed_filters(company=company))


def _scoped_bed_subset(bed_names: list[str], company: str | None) -> bool:
	if not bed_names:
		return False
	return len(bed_names) < _company_inpatient_bed_count(company)


def _companies_for_beds(bed_names: list[str]) -> set[str]:
	return {
		row
		for row in frappe.get_all(
			"Healthcare Service Unit",
			filters={"name": ["in", bed_names]},
			pluck="company",
		)
		if row
	}


def _intended_admission_date(record: dict) -> date | None:
	ordered_for = record.get("admission_ordered_for")
	if ordered_for:
		return getdate(ordered_for)
	scheduled = record.get("scheduled_date")
	if scheduled:
		return getdate(scheduled)
	return None


def _pending_admissions_count(
	company: str | None,
	horizon_end: date,
	bed_names: list[str],
) -> int:
	if not bed_names:
		return 0
	horizon_start = getdate()
	if horizon_start > horizon_end:
		return 0
	filters: dict = {"status": "Admission Scheduled"}
	scoped_subset = _scoped_bed_subset(bed_names, company)
	if company:
		filters["company"] = company
	elif scoped_subset:
		bed_companies = _companies_for_beds(bed_names)
		if not bed_companies:
			return 0
		filters["company"] = ["in", list(bed_companies)]
	bed_types: set[str] = set()
	if scoped_subset:
		bed_types = {
			t
			for t in frappe.get_all(
				"Healthcare Service Unit",
				filters={"name": ["in", bed_names]},
				pluck="service_unit_type",
			)
			if t
		}
		if not bed_types:
			return 0
	records = frappe.get_all(
		"Inpatient Record",
		filters=filters,
		fields=["admission_ordered_for", "scheduled_date", "admission_service_unit_type"],
	)
	count = 0
	for row in records:
		arrival = _intended_admission_date(row)
		if not arrival or arrival < horizon_start or arrival > horizon_end:
			continue
		if scoped_subset and row.admission_service_unit_type not in bed_types:
			continue
		count += 1
	return count


def _pending_discharges_in_scope(bed_names: list[str], horizon_end: date) -> int:
	if not bed_names:
		return 0
	parents = frappe.get_all(
		"Inpatient Occupancy",
		filters={"service_unit": ["in", bed_names], "left": 0},
		pluck="parent",
		distinct=True,
	)
	if not parents:
		return 0
	horizon_start = getdate()
	if horizon_start > horizon_end:
		return 0
	records = frappe.get_all(
		"Inpatient Record",
		filters={"name": ["in", parents], "status": "Discharge Scheduled"},
		fields=["expected_discharge"],
	)
	count = 0
	for row in records:
		if not row.expected_discharge:
			count += 1
			continue
		discharge_on = getdate(row.expected_discharge)
		if horizon_start <= discharge_on <= horizon_end:
			count += 1
	return count


def basic_capacity_projection(bed_names: list[str], *, company: str | None = None) -> dict:
	total = len(bed_names)
	current = len(physically_occupied_bed_names(bed_names))
	vacant = max(0, total - current)
	horizon_end = getdate(add_to_date(now_datetime(), days=PROJECTION_HORIZON_DAYS))
	pending_adm = _pending_admissions_count(company, horizon_end, bed_names)
	pending_dis = _pending_discharges_in_scope(bed_names, horizon_end)
	net_demand = pending_adm - pending_dis
	projected = max(0, min(total, current + net_demand))
	rate = flt(projected * 100.0 / total, 2) if total else 0.0
	return {
		"total_beds": total,
		"current_occupied_beds": current,
		"current_occupancy_rate": flt(current * 100.0 / total, 2) if total else 0.0,
		"vacant_beds": vacant,
		"projected_occupied_beds": projected,
		"projected_occupancy_rate": rate,
		"pending_admissions": pending_adm,
		"pending_discharges": pending_dis,
		"net_scheduled_demand": net_demand,
		"capacity_surplus_beds": vacant - net_demand,
		"projection_horizon_days": PROJECTION_HORIZON_DAYS,
		"assumptions": _(PROJECTION_ASSUMPTIONS).format(days=PROJECTION_HORIZON_DAYS),
		"threshold_status": classify_occupancy_rate(rate),
	}


def build_capacity_planning(
	*,
	user: str | None = None,
	company: str | None = None,
	ward: str | None = None,
	from_date: date | None = None,
	to_date: date | None = None,
) -> dict:
	to_date = to_date or getdate()
	from_date = from_date or getdate(add_to_date(to_date, days=-13))
	beds = get_report_bed_names(user=user, company=company, ward=ward)
	daily = daily_occupancy_rates(beds, from_date, to_date)
	return {
		"beds": beds,
		"hospital_summary": scoped_capacity_summary(beds),
		"ward_summaries": ward_capacity_summaries(beds),
		"daily_trend": daily,
		"peak_periods": identify_peak_periods(daily),
		"projection": basic_capacity_projection(beds, company=company),
		"thresholds": get_capacity_thresholds(),
		"peak_period_help": _(PEAK_PERIOD_HELP),
		"demand_capacity_row_help": _(DEMAND_CAPACITY_ROW_HELP),
	}
