# Copyright (c) 2025, Tacten and contributors

import frappe
from frappe import _
from frappe.utils import get_datetime, getdate

from healthcare.healthcare.bed_management.bed_kpi import METRIC_DEFINITIONS, build_kpi_summary
from healthcare.healthcare.bed_management.ward_report_scope import get_report_bed_names


def execute(filters=None):
	filters = filters or {}
	from_date = get_datetime(filters.get("from_date")) if filters.get("from_date") else None
	to_date = get_datetime(filters.get("to_date")) if filters.get("to_date") else None
	beds = get_report_bed_names(
		company=filters.get("company"),
		ward=filters.get("ward"),
	)
	summary = build_kpi_summary(beds, from_date, to_date)

	rows = []
	for key in (
		"bed_occupancy_rate",
		"avg_bed_turnaround_hours",
		"avg_cleaning_duration_hours",
		"avg_bed_downtime_hours",
		"reservation_episode_count",
		"avg_reservation_duration_hours",
	):
		definition = METRIC_DEFINITIONS[key]
		value = summary.get(key, 0)
		rows.append(
			{
				"metric": definition.label,
				"value": value,
				"population": definition.population,
				"numerator": definition.numerator,
				"denominator": definition.denominator,
				"period": definition.period,
				"exclusions": definition.exclusions,
			}
		)

	return get_columns(), rows


def get_columns():
	return [
		{"fieldname": "metric", "label": _("Metric"), "fieldtype": "Data", "width": 220},
		{"fieldname": "value", "label": _("Value"), "fieldtype": "Float", "width": 100},
		{"fieldname": "population", "label": _("Population"), "fieldtype": "Small Text", "width": 220},
		{"fieldname": "numerator", "label": _("Numerator"), "fieldtype": "Small Text", "width": 220},
		{"fieldname": "denominator", "label": _("Denominator"), "fieldtype": "Small Text", "width": 200},
		{"fieldname": "period", "label": _("Period"), "fieldtype": "Small Text", "width": 160},
		{"fieldname": "exclusions", "label": _("Exclusions"), "fieldtype": "Small Text", "width": 200},
	]
