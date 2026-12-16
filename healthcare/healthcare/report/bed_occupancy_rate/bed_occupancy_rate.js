// Copyright (c) 2025, Tacten and contributors

frappe.query_reports["BED OCCUPANCY RATE"] = {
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
			fieldname: "report_date",
			label: __("Report Date"),
			fieldtype: "Date",
			default: frappe.datetime.get_today(),
		},
	],
};
