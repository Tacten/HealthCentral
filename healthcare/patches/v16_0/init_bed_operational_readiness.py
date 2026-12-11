import frappe

from healthcare.healthcare.bed_management.operational_readiness import VACANT


def execute():
	frappe.db.sql(
		"""
		UPDATE `tabHealthcare Service Unit`
		SET operational_readiness = %s
		WHERE inpatient_occupancy = 1
			AND (operational_readiness IS NULL OR operational_readiness = '')
		""",
		VACANT,
	)
