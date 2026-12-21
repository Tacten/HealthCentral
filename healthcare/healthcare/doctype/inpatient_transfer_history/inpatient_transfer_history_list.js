// Copyright (c) 2025, Tacten and contributors

frappe.listview_settings["Inpatient Transfer History"] = {
	onload(listview) {
		const inpatient_record =
			frappe.route_options?.inpatient_record ||
			frappe.utils.get_url_arg("inpatient_record");
		if (frappe.route_options?.inpatient_record) {
			frappe.route_options = {};
		}
		if (inpatient_record) {
			listview.filter_area.add(
				[
					[
						"Inpatient Transfer History",
						"inpatient_record",
						"=",
						inpatient_record,
					],
				],
				true,
			);
		}
	},
};
