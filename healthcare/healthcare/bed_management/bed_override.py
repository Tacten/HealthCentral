# Copyright (c) 2025, Tacten and contributors

from __future__ import annotations

import frappe
from frappe.utils import now_datetime

from healthcare.healthcare.bed_management.bed_permissions import assert_may_override


def insert_bed_override_log(
	override_type: str,
	reason: str,
	*,
	reference_doctype: str | None = None,
	reference_name: str | None = None,
	service_unit: str | None = None,
	detail: str | None = None,
) -> str:
	doc = frappe.get_doc(
		{
			"doctype": "Bed Management Override Log",
			"override_type": override_type,
			"reason": reason.strip(),
			"reference_doctype": reference_doctype,
			"reference_name": reference_name,
			"service_unit": service_unit,
			"detail": detail,
			"overridden_by": frappe.session.user,
			"overridden_on": now_datetime(),
		}
	)
	doc.insert(ignore_permissions=True)
	return doc.name


def record_bed_override(
	override_type: str,
	reason: str,
	*,
	reference_doctype: str | None = None,
	reference_name: str | None = None,
	service_unit: str | None = None,
	detail: str | None = None,
) -> str:
	assert_may_override(override_type, reason)
	return insert_bed_override_log(
		override_type,
		reason,
		reference_doctype=reference_doctype,
		reference_name=reference_name,
		service_unit=service_unit,
		detail=detail,
	)
