// Copyright (c) 2025, Tacten and contributors

const ACTIVE = ["Open", "Assigned", "In Progress", "Pending Verification"];

function call_lifecycle(method, frm, extra = {}) {
	return frappe.call({
		method: `healthcare.healthcare.bed_management.housekeeping_task.${method}`,
		args: { name: frm.doc.name, ...extra },
		freeze: true,
		callback() {
			frm.reload_doc();
		},
	});
}

frappe.ui.form.on("Bed Housekeeping Task", {
	refresh(frm) {
		if (frm.is_new() || !ACTIVE.includes(frm.doc.status)) {
			return;
		}

		if (frm.doc.status === "Open") {
			frm.add_custom_button(__("Assign to Me"), () =>
				call_lifecycle("assign_housekeeping_task", frm),
			);
		}

		if (frm.doc.status === "Assigned") {
			frm.add_custom_button(__("Start Cleaning"), () =>
				call_lifecycle("start_housekeeping_cleaning", frm),
			);
		}

		if (frm.doc.status === "In Progress") {
			frm.add_custom_button(__("Complete Cleaning"), () => {
				frappe.prompt(
					[
						{
							fieldname: "exception_remarks",
							label: __("Exception Remarks"),
							fieldtype: "Small Text",
						},
					],
					values =>
						call_lifecycle("complete_housekeeping_cleaning", frm, {
							exception_remarks: values.exception_remarks,
						}),
					__("Complete Cleaning"),
				);
			});
		}

		if (frm.doc.status === "Pending Verification") {
			frm.add_custom_button(__("Verify Bed Ready"), () =>
				call_lifecycle("verify_housekeeping_task", frm),
			);
			frm.add_custom_button(
				__("Request Re-clean"),
				() => {
					frappe.prompt(
						[
							{
								fieldname: "exception_remarks",
								label: __("Re-clean Remarks"),
								fieldtype: "Small Text",
								reqd: 1,
							},
						],
						values =>
							call_lifecycle("request_housekeeping_reclean", frm, {
								exception_remarks: values.exception_remarks,
							}),
						__("Request Re-clean"),
					);
				},
				__("Actions"),
			);
		}
	},
});
