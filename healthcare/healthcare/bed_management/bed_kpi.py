# Copyright (c) 2025, Tacten and contributors

"""Bed operational KPIs (BM-E13 / spec §13).

Each metric documents population, numerator, denominator, period, and exclusions for reports.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

import frappe
from frappe import _
from frappe.utils import flt, get_datetime, time_diff_in_seconds

from healthcare.healthcare.bed_management.operational_readiness import (
	BLOCKED,
	CLEANING,
	MAINTENANCE,
	READY,
	RESERVED,
	VACANT,
)

ALLOCATABLE_READY_STATES = frozenset({VACANT, READY})
DOWNTIME_STATES = frozenset({MAINTENANCE, BLOCKED})


@dataclass(frozen=True)
class MetricDefinition:
	key: str
	label: str
	population: str
	numerator: str
	denominator: str
	period: str
	exclusions: str


METRIC_DEFINITIONS: dict[str, MetricDefinition] = {
	"bed_occupancy_rate": MetricDefinition(
		key="bed_occupancy_rate",
		label="Bed Occupancy Rate (%)",
		population="Active inpatient beds in ward/report scope (non-group; deactivated beds excluded)",
		numerator="Beds with active physical occupancy (Inpatient Occupancy with left = 0)",
		denominator="Active inpatient beds in scope",
		period="Point-in-time at report execution",
		exclusions=(
			"Group nodes and deactivated beds (BR-G5). Numerator uses physical Inpatient Occupancy, "
			"not Healthcare Service Unit occupancy_status (Inpatient Occupancy chart)."
		),
	),
	"avg_bed_turnaround_hours": MetricDefinition(
		key="avg_bed_turnaround_hours",
		label="Avg Bed Turnaround (hours)",
		population="Completed inpatient stays with check-out in the report period",
		numerator="Sum of hours from occupancy check-out to first operational Vacant or Ready",
		denominator="Number of completed stay check-outs in period",
		period="Filter from_date / to_date on occupancy check_out",
		exclusions="Turnaround includes cleaning when it occurs before Ready/Vacant; not equal to cleaning-only duration",
	),
	"avg_cleaning_duration_hours": MetricDefinition(
		key="avg_cleaning_duration_hours",
		label="Avg Cleaning Duration (hours)",
		population="Completed housekeeping tasks with cleaning timestamps in the report period",
		numerator="Sum of hours from cleaning_started_on to cleaning_ended_on on Bed Housekeeping Task",
		denominator="Number of completed cleaning tasks in period",
		period="Filter from_date / to_date on cleaning_ended_on",
		exclusions="Excludes queue and verification wait while bed is in Cleaning (BR-G6); distinct from bed turnaround",
	),
	"avg_bed_downtime_hours": MetricDefinition(
		key="avg_bed_downtime_hours",
		label="Avg Maintenance/Blocked Downtime (hours)",
		population="Operational readiness intervals in Maintenance or Blocked",
		numerator="Sum of hours in Maintenance or Blocked until operational Vacant or Ready",
		denominator="Number of downtime episodes completed in period",
		period="Filter from_date / to_date on return-to-service timestamp",
		exclusions="Cleaning time is excluded (separate metric)",
	),
	"reservation_episode_count": MetricDefinition(
		key="reservation_episode_count",
		label="Reservation Episodes",
		population="Operational readiness transitions into Reserved",
		numerator="Count of Reserved episodes starting in period",
		denominator="N/A (count metric)",
		period="Filter from_date / to_date on timestamp entering Reserved (to_state)",
		exclusions="Protected-state bed days; not admissions",
	),
	"avg_reservation_duration_hours": MetricDefinition(
		key="avg_reservation_duration_hours",
		label="Avg Reservation Duration (hours)",
		population="Reserved operational intervals completed in period",
		numerator="Sum of hours in Reserved until exit",
		denominator="Number of completed Reserved episodes",
		period="Filter from_date / to_date on Reserved exit",
		exclusions="Overlapping reservation DocType rules apply when reservation feature is enabled",
	),
}


def metric_text_for_report(key: str) -> dict[str, str]:
	definition = METRIC_DEFINITIONS[key]
	return {
		"label": _(definition.label),
		"population": _(definition.population),
		"numerator": _(definition.numerator),
		"denominator": _(definition.denominator),
		"period": _(definition.period),
		"exclusions": _(definition.exclusions),
	}


def physically_occupied_bed_names(bed_names: list[str]) -> set[str]:
	if not bed_names:
		return set()
	return set(
		frappe.get_all(
			"Inpatient Occupancy",
			filters={"service_unit": ["in", bed_names], "left": 0},
			pluck="service_unit",
			distinct=True,
		)
	)


def _interval_overlaps_range(
	row,
	from_moment: datetime | None,
	to_moment: datetime | None,
) -> bool:
	check_in = get_datetime(row.check_in) if row.check_in else None
	if not check_in:
		return False
	if not row.left:
		interval_end = to_moment or check_in
	else:
		check_out = get_datetime(row.check_out) if row.check_out else None
		if not check_out:
			return False
		interval_end = check_out
	range_start = from_moment or check_in
	range_end = to_moment or interval_end
	return check_in <= range_end and interval_end >= range_start


def load_inpatient_occupancy_intervals(
	bed_names: list[str],
	*,
	from_moment: datetime | None = None,
	to_moment: datetime | None = None,
) -> list[dict]:
	if not bed_names:
		return []
	rows = frappe.get_all(
		"Inpatient Occupancy",
		filters={"service_unit": ["in", bed_names]},
		fields=["service_unit", "check_in", "check_out", "left"],
	)
	if from_moment is None and to_moment is None:
		return rows
	return [row for row in rows if _interval_overlaps_range(row, from_moment, to_moment)]


def _intervals_by_bed(intervals: list[dict]) -> dict[str, list]:
	grouped: dict[str, list] = {}
	for row in intervals:
		grouped.setdefault(row.service_unit, []).append(row)
	return grouped


def _interval_covers_moment(row, moment: datetime) -> bool:
	check_in = get_datetime(row.check_in) if row.check_in else None
	if not check_in or check_in > moment:
		return False
	if not row.left:
		return True
	check_out = get_datetime(row.check_out) if row.check_out else None
	if not check_out:
		return False
	return check_out > moment


def physically_occupied_bed_names_at(
	bed_names: list[str],
	moment: datetime,
	*,
	intervals: list[dict] | None = None,
	intervals_by_bed: dict[str, list] | None = None,
) -> set[str]:
	"""Physical occupancy at a point in time (same rules as BM-E13 numerator)."""
	if not bed_names:
		return set()
	if intervals_by_bed is None:
		if intervals is None:
			intervals = load_inpatient_occupancy_intervals(bed_names)
		intervals_by_bed = _intervals_by_bed(intervals)
	occupied: set[str] = set()
	moment = get_datetime(moment)
	for bed in bed_names:
		for row in intervals_by_bed.get(bed, []):
			if _interval_covers_moment(row, moment):
				occupied.add(bed)
				break
	return occupied


def compute_bed_occupancy_rate(bed_names: Iterable[str]) -> dict:
	beds = list(bed_names)
	denominator = len(beds)
	if not denominator:
		return {
			"bed_occupancy_rate": 0.0,
			"occupied_beds": 0,
			"total_beds": 0,
		}
	occupied_set = physically_occupied_bed_names(beds)
	occupied = sum(1 for bed in beds if bed in occupied_set)
	rate = flt(occupied * 100.0 / denominator, 2)
	return {
		"bed_occupancy_rate": rate,
		"occupied_beds": occupied,
		"total_beds": denominator,
	}


def _history_for_beds(bed_names: list[str], from_date: datetime | None, to_date: datetime | None):
	if not bed_names:
		return []
	filters: dict = {"service_unit": ["in", bed_names]}
	rows = frappe.get_all(
		"Bed Operational Status History",
		filters=filters,
		fields=["service_unit", "from_state", "to_state", "changed_on"],
		order_by="service_unit asc, changed_on asc",
	)
	if from_date or to_date:
		result = []
		for row in rows:
			when = get_datetime(row.changed_on)
			if from_date and when < from_date:
				continue
			if to_date and when > to_date:
				continue
			result.append(row)
		return result
	return rows


def _interval_durations_hours(
	bed_names: list[str],
	*,
	state_set: frozenset[str],
	exit_states: frozenset[str],
	from_date: datetime | None,
	to_date: datetime | None,
	complete_by_field: str = "exit",
) -> list[float]:
	"""Durations (hours) spent in state_set until transitioning to exit_states."""
	by_bed: dict[str, list] = {}
	for row in _history_for_beds(bed_names, None, None):
		by_bed.setdefault(row.service_unit, []).append(row)

	durations: list[float] = []
	for _bed, rows in by_bed.items():
		open_start: datetime | None = None
		for row in rows:
			changed = get_datetime(row.changed_on)
			to_state = row.to_state or ""
			from_state = row.from_state or ""
			if to_state in state_set and open_start is None:
				open_start = changed
			if from_state in state_set:
				if to_state in exit_states and open_start is not None:
					exit_at = changed
					if complete_by_field == "exit":
						if from_date and exit_at < from_date:
							open_start = None
							continue
						if to_date and exit_at > to_date:
							open_start = None
							continue
					seconds = time_diff_in_seconds(exit_at, open_start)
					if seconds > 0:
						durations.append(seconds / 3600.0)
					open_start = None
				elif to_state not in state_set:
					open_start = None
	return durations


def compute_avg_hours(durations: list[float]) -> float:
	if not durations:
		return 0.0
	return flt(sum(durations) / len(durations), 2)


def compute_cleaning_durations_hours(
	bed_names: list[str], from_date: datetime | None, to_date: datetime | None
) -> list[float]:
	if not bed_names or not frappe.db.table_exists("Bed Housekeeping Task"):
		return []
	tasks = frappe.get_all(
		"Bed Housekeeping Task",
		filters={
			"service_unit": ["in", bed_names],
			"status": "Completed",
			"cleaning_started_on": ["is", "set"],
			"cleaning_ended_on": ["is", "set"],
		},
		fields=["cleaning_started_on", "cleaning_ended_on"],
	)
	durations: list[float] = []
	for task in tasks:
		ended = get_datetime(task.cleaning_ended_on)
		started = get_datetime(task.cleaning_started_on)
		if from_date and ended < from_date:
			continue
		if to_date and ended > to_date:
			continue
		seconds = time_diff_in_seconds(ended, started)
		if seconds > 0:
			durations.append(seconds / 3600.0)
	return durations


def compute_downtime_durations_hours(
	bed_names: list[str], from_date: datetime | None, to_date: datetime | None
) -> list[float]:
	return _interval_durations_hours(
		bed_names,
		state_set=DOWNTIME_STATES,
		exit_states=ALLOCATABLE_READY_STATES,
		from_date=from_date,
		to_date=to_date,
	)


def count_reservation_starts_in_period(
	bed_names: list[str], from_date: datetime | None, to_date: datetime | None
) -> int:
	count = 0
	for row in _history_for_beds(bed_names, None, None):
		if (row.to_state or "") != RESERVED:
			continue
		started = get_datetime(row.changed_on)
		if from_date and started < from_date:
			continue
		if to_date and started > to_date:
			continue
		count += 1
	return count


def compute_reservation_durations_hours(
	bed_names: list[str], from_date: datetime | None, to_date: datetime | None
) -> list[float]:
	return _interval_durations_hours(
		bed_names,
		state_set=frozenset({RESERVED}),
		exit_states=ALLOCATABLE_READY_STATES | frozenset({CLEANING, MAINTENANCE, BLOCKED}),
		from_date=from_date,
		to_date=to_date,
	)


def _operational_state_at(history_rows: list, moment: datetime) -> str | None:
	state = None
	for row in history_rows:
		changed = get_datetime(row.changed_on)
		if changed > moment:
			break
		state = row.to_state or state
	return state


def compute_turnaround_durations_hours(
	bed_names: list[str], from_date: datetime | None, to_date: datetime | None
) -> list[float]:
	if not bed_names:
		return []
	occupancies = frappe.get_all(
		"Inpatient Occupancy",
		filters={
			"service_unit": ["in", bed_names],
			"left": 1,
			"check_out": ["is", "set"],
		},
		fields=["service_unit", "check_in", "check_out"],
		order_by="service_unit asc, check_out asc",
	)
	occupancies_by_bed: dict[str, list] = {}
	for occ in occupancies:
		occupancies_by_bed.setdefault(occ.service_unit, []).append(occ)

	history_by_bed: dict[str, list] = {}
	for row in _history_for_beds(bed_names, None, None):
		history_by_bed.setdefault(row.service_unit, []).append(row)

	durations: list[float] = []
	for bed, stays in occupancies_by_bed.items():
		history = history_by_bed.get(bed, [])
		for index, occ in enumerate(stays):
			checkout = get_datetime(occ.check_out)
			if from_date and checkout < from_date:
				continue
			if to_date and checkout > to_date:
				continue
			next_checkin = None
			for later in stays[index + 1 :]:
				check_in = get_datetime(later.check_in) if later.check_in else None
				if check_in and check_in > checkout:
					next_checkin = check_in
					break
			state_at_checkout = _operational_state_at(history, checkout)
			if state_at_checkout is not None and state_at_checkout in ALLOCATABLE_READY_STATES:
				durations.append(0.0)
				continue
			ready_at = None
			for row in history:
				changed = get_datetime(row.changed_on)
				if changed <= checkout:
					continue
				if next_checkin and changed >= next_checkin:
					break
				if (row.to_state or "") in ALLOCATABLE_READY_STATES:
					ready_at = changed
					break
			if ready_at is None:
				continue
			seconds = time_diff_in_seconds(ready_at, checkout)
			durations.append(max(0.0, seconds) / 3600.0)
	return durations


def build_kpi_summary(
	bed_names: list[str],
	from_date: datetime | None,
	to_date: datetime | None,
) -> dict[str, float | int]:
	occupancy = compute_bed_occupancy_rate(bed_names)
	turnarounds = compute_turnaround_durations_hours(bed_names, from_date, to_date)
	cleanings = compute_cleaning_durations_hours(bed_names, from_date, to_date)
	downtimes = compute_downtime_durations_hours(bed_names, from_date, to_date)
	res_starts = count_reservation_starts_in_period(bed_names, from_date, to_date)
	reservations = compute_reservation_durations_hours(bed_names, from_date, to_date)
	return {
		"bed_occupancy_rate": occupancy["bed_occupancy_rate"],
		"occupied_beds": occupancy["occupied_beds"],
		"total_beds": occupancy["total_beds"],
		"avg_bed_turnaround_hours": compute_avg_hours(turnarounds),
		"avg_cleaning_duration_hours": compute_avg_hours(cleanings),
		"avg_bed_downtime_hours": compute_avg_hours(downtimes),
		"reservation_episode_count": res_starts,
		"avg_reservation_duration_hours": compute_avg_hours(reservations),
		"turnaround_sample_size": len(turnarounds),
		"cleaning_sample_size": len(cleanings),
	}
