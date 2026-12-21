# Copyright (c) 2025, Tacten and contributors
# For license information, please see license.txt

from __future__ import annotations

from datetime import datetime

import frappe
from frappe.utils import get_datetime, now_datetime


def billing_cutoff_from_invoice_item(invoice_item) -> datetime:
	if invoice_item and invoice_item.get("name"):
		item_meta = frappe.get_meta("Sales Invoice Item", cached=True)
		if item_meta.has_field("inpatient_billing_cutoff"):
			item_cutoff = frappe.db.get_value(
				"Sales Invoice Item",
				invoice_item.name,
				"inpatient_billing_cutoff",
			)
			if item_cutoff:
				return get_datetime(item_cutoff)
	if invoice_item and invoice_item.get("inpatient_billing_cutoff"):
		return get_datetime(invoice_item.inpatient_billing_cutoff)
	reference_dn = invoice_item and (invoice_item.get("reference_dn") or invoice_item.get("reference_name"))
	if reference_dn and invoice_item.get("reference_dt") == "Inpatient Occupancy":
		billing_time = frappe.db.get_value(
			"Inpatient Occupancy",
			reference_dn,
			"scheduled_billing_time",
		)
		if billing_time:
			return get_datetime(billing_time)
	if invoice_item and invoice_item.get("name"):
		creation = frappe.db.get_value("Sales Invoice Item", invoice_item.name, "creation")
		if creation:
			return get_datetime(creation)
	if invoice_item and invoice_item.get("creation"):
		return get_datetime(invoice_item.creation)
	return now_datetime()


def close_invoiced_open_occupancy(occupancy_name: str, *, invoice_item=None) -> bool:
	"""Close the billed interval; continue the stay only while the patient is still admitted."""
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

	check_out = billing_cutoff_from_invoice_item(invoice_item)
	final_billing = ip.status == "Discharge Scheduled"

	closed = False
	for occ in ip.inpatient_occupancies:
		if occ.name != occupancy_name:
			continue
		occ.invoiced = 1
		if final_billing:
			# Physical checkout and Vacant status stay with discharge_patient().
			pass
		else:
			occ.left = 1
			occ.check_out = check_out
			ip.append(
				"inpatient_occupancies",
				{
					"service_unit": occ.service_unit,
					"check_in": check_out,
					"left": 0,
					"transferred_for_procedure": occ.transferred_for_procedure,
				},
			)
		closed = True
		break

	if not closed:
		return False

	ip.save(ignore_permissions=True)
	return True


def _occupancy_has_live_invoice_reference(occupancy_name: str) -> bool:
	return bool(
		frappe.db.exists(
			"Sales Invoice Item",
			{"reference_dt": "Inpatient Occupancy", "reference_dn": occupancy_name, "docstatus": 1},
		)
	)


def restore_occupancy_continuity_after_invoice_cancel(occupancy_name: str) -> None:
	"""Undo an occupancy split when the invoice that closed the first segment is cancelled."""
	details = frappe.db.get_value(
		"Inpatient Occupancy",
		occupancy_name,
		["parent", "service_unit", "left", "invoiced", "check_out"],
		as_dict=True,
	)
	if not details:
		return
	if not details.invoiced:
		return

	if not details.left:
		frappe.db.set_value("Inpatient Occupancy", occupancy_name, "invoiced", 0)
		return

	ip = frappe.get_doc("Inpatient Record", details.parent)
	continuation = None
	for occ in ip.inpatient_occupancies:
		if occ.left or occ.service_unit != details.service_unit:
			continue
		if not details.check_out or get_datetime(occ.check_in) != get_datetime(details.check_out):
			continue
		continuation = occ
		break

	if not continuation:
		frappe.db.set_value("Inpatient Occupancy", occupancy_name, "invoiced", 0)
		return

	if continuation.invoiced or _occupancy_has_live_invoice_reference(continuation.name):
		frappe.db.set_value("Inpatient Occupancy", occupancy_name, "invoiced", 0)
		return

	for occ in list(ip.inpatient_occupancies):
		if occ.name == occupancy_name:
			occ.invoiced = 0
			occ.left = 0
			occ.check_out = None
		elif occ.name == continuation.name:
			ip.remove(occ)

	ip.save(ignore_permissions=True)
