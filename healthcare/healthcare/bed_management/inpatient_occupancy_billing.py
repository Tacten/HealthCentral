# Copyright (c) 2025, Tacten and contributors

from __future__ import annotations

import frappe
from frappe.utils import now_datetime


def close_invoiced_open_occupancy(occupancy_name: str) -> bool:
	"""Close the billed interval and open a continuation row when the patient remains in the bed."""
	details = frappe.db.get_value(
		"Inpatient Occupancy",
		occupancy_name,
		["parent", "service_unit", "left"],
		as_dict=True,
	)
	if not details or details.left:
		return False

	ip = frappe.get_doc("Inpatient Record", details.parent)
	if ip.status in ("Discharged", "Cancelled"):
		return False

	check_out = now_datetime()
	closed = False
	for occ in ip.inpatient_occupancies:
		if occ.name != occupancy_name:
			continue
		occ.left = 1
		occ.check_out = check_out
		occ.invoiced = 1
		ip.append(
			"inpatient_occupancies",
			{"service_unit": occ.service_unit, "check_in": check_out, "left": 0},
		)
		closed = True
		break

	if not closed:
		return False

	ip.save(ignore_permissions=True)
	return True
