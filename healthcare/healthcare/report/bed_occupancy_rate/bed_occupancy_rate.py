# Copyright (c) 2025, Tacten and contributors

from frappe import _

from healthcare.healthcare.bed_management.bed_kpi import METRIC_DEFINITIONS, compute_bed_occupancy_rate
from healthcare.healthcare.bed_management.ward_report_scope import get_report_bed_names


def execute(filters=None):
	filters = filters or {}
	beds = get_report_bed_names(
		company=filters.get("company"),
		ward=filters.get("ward"),
	)
	summary = compute_bed_occupancy_rate(beds)
	definition = METRIC_DEFINITIONS["bed_occupancy_rate"]

	columns = get_columns()
	data = [
		{
			"bed_occupancy_rate": summary["bed_occupancy_rate"],
			"occupied_beds": summary["occupied_beds"],
			"total_beds": summary["total_beds"],
			"population": definition.population,
			"numerator": definition.numerator,
			"denominator": definition.denominator,
			"period": definition.period,
			"exclusions": definition.exclusions,
		}
	]
	return columns, data


def get_columns():
	return [
		{
			"fieldname": "bed_occupancy_rate",
			"label": _("Bed Occupancy Rate (%)"),
			"fieldtype": "Float",
			"width": 150,
		},
		{"fieldname": "occupied_beds", "label": _("Occupied Beds"), "fieldtype": "Int", "width": 120},
		{"fieldname": "total_beds", "label": _("Total Beds"), "fieldtype": "Int", "width": 100},
		{"fieldname": "population", "label": _("Population"), "fieldtype": "Small Text", "width": 200},
		{"fieldname": "numerator", "label": _("Numerator"), "fieldtype": "Small Text", "width": 200},
		{"fieldname": "denominator", "label": _("Denominator"), "fieldtype": "Small Text", "width": 200},
		{"fieldname": "period", "label": _("Period"), "fieldtype": "Small Text", "width": 160},
		{"fieldname": "exclusions", "label": _("Exclusions"), "fieldtype": "Small Text", "width": 200},
	]
