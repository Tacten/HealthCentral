// Copyright (c) 2025, Tacten and contributors

frappe.listview_settings["Bed Housekeeping Task"] = {
	onload(listview) {
		if (frappe.boot.user.roles.includes("Housekeeping User")) {
			frappe.call({
				method: "healthcare.healthcare.bed_management.housekeeping_task.refresh_overdue_housekeeping_tasks",
				callback() {
					listview.refresh();
				},
			});
		}
	},
};
