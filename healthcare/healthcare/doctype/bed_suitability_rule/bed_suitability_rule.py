# Copyright (c) 2025, Tacten and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class BedSuitabilityRule(Document):
	def validate(self):
		if self.company and self.rule_type:
			filters = {"company": self.company, "rule_type": self.rule_type}
			if not self.is_new():
				filters["name"] = ["!=", self.name]
			if frappe.db.exists("Bed Suitability Rule", filters):
				frappe.throw(
					_("A suitability rule for {0} already exists for {1}.").format(
						frappe.bold(self.rule_type), frappe.bold(self.company)
					),
					title=_("Duplicate Rule"),
				)


def on_doctype_update():
	frappe.db.add_unique(
		"Bed Suitability Rule",
		["company", "rule_type"],
		constraint_name="unique_bed_suitability_rule_company_type",
	)
