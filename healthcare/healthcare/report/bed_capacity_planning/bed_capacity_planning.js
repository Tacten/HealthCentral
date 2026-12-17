// Copyright (c) 2025, Tacten and contributors

frappe.query_reports["Bed Capacity Planning"] = {
	filters: [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_user_default("Company"),
		},
		{
			fieldname: "ward",
			label: __("Ward"),
			fieldtype: "Link",
			options: "Healthcare Service Unit",
			get_query: function () {
				return {
					filters: { is_group: 1, inpatient_occupancy: 0 },
				};
			},
		},
		{
			fieldname: "from_date",
			label: __("Trend From"),
			fieldtype: "Date",
			default: frappe.datetime.add_days(frappe.datetime.get_today(), -13),
		},
		{
			fieldname: "to_date",
			label: __("Trend To"),
			fieldtype: "Date",
			default: frappe.datetime.get_today(),
		},
	],
};
