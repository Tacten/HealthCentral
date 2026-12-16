# Copyright (c) 2025, Tacten and contributors

from frappe import _
from frappe.utils import getdate

from healthcare.healthcare.bed_management.bed_capacity import build_capacity_planning


def execute(filters=None):
	filters = filters or {}
	from_date = getdate(filters.get("from_date")) if filters.get("from_date") else None
	to_date = getdate(filters.get("to_date")) if filters.get("to_date") else None
	plan = build_capacity_planning(
		company=filters.get("company"),
		ward=filters.get("ward"),
		from_date=from_date,
		to_date=to_date,
	)
	rows: list[dict] = []

	for summary in plan["ward_summaries"]:
		rows.append(
			{
				"section": _("Ward summary (current)"),
				"ward": summary["ward"],
				"period_label": _("Now"),
				"total_beds": summary["total_beds"],
				"occupied_beds": summary["occupied_beds"],
				"occupancy_rate": summary["occupancy_rate"],
				"threshold_status": summary["threshold_status"],
				"detail": "",
			}
		)

	for day_row in plan["daily_trend"]:
		rows.append(
			{
				"section": _("Daily trend"),
				"ward": filters.get("ward") or _("All scoped beds"),
				"period_label": day_row["period_date"],
				"total_beds": day_row["total_beds"],
				"occupied_beds": day_row["occupied_beds"],
				"occupancy_rate": day_row["occupancy_rate"],
				"threshold_status": day_row["threshold_status"],
				"detail": _("Peak day") if day_row["is_peak_day"] else "",
			}
		)

	for peak in plan["peak_periods"]:
		rows.append(
			{
				"section": _("Peak period"),
				"ward": filters.get("ward") or _("All scoped beds"),
				"period_label": f"{peak['peak_from']} – {peak['peak_to']}",
				"total_beds": "",
				"occupied_beds": "",
				"occupancy_rate": peak["peak_max_occupancy_rate"],
				"threshold_status": _("Peak"),
				"detail": plan["peak_period_help"],
			}
		)

	proj = plan["projection"]
	rows.append(
		{
			"section": _("Projection"),
			"ward": _("All scoped beds"),
			"period_label": _("+{0} days").format(proj["projection_horizon_days"]),
			"total_beds": proj["total_beds"],
			"occupied_beds": proj["projected_occupied_beds"],
			"occupancy_rate": proj["projected_occupancy_rate"],
			"threshold_status": proj["threshold_status"],
			"detail": proj["assumptions"],
		}
	)

	return get_columns(), rows


def get_columns():
	return [
		{"fieldname": "section", "label": _("Section"), "fieldtype": "Data", "width": 160},
		{"fieldname": "ward", "label": _("Ward / Scope"), "fieldtype": "Data", "width": 180},
		{"fieldname": "period_label", "label": _("Period"), "fieldtype": "Data", "width": 140},
		{"fieldname": "total_beds", "label": _("Total Beds"), "fieldtype": "Int", "width": 90},
		{"fieldname": "occupied_beds", "label": _("Occupied"), "fieldtype": "Int", "width": 90},
		{"fieldname": "occupancy_rate", "label": _("Occupancy %"), "fieldtype": "Float", "width": 100},
		{"fieldname": "threshold_status", "label": _("Threshold"), "fieldtype": "Data", "width": 90},
		{"fieldname": "detail", "label": _("Notes / Assumptions"), "fieldtype": "Small Text", "width": 280},
	]
