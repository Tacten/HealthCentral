// Copyright (c) 2025, Tacten and contributors

const ACTIVE = ["Open", "Assigned", "In Progress", "Pending Verification"];
const HOUSEKEEPING_ASSIGN_ROLES = new Set([
	"Healthcare Administrator",
	"System Manager",
	"Nursing User",
]);

function user_may_assign_housekeeping_staff() {
	return frappe.user_roles.some(role => HOUSEKEEPING_ASSIGN_ROLES.has(role));
}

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
		if (frm.is_new()) {
			return;
		}

		if (frm.doc.status === "Cancelled" && user_may_assign_housekeeping_staff()) {
			frm.add_custom_button(
				__("Amend"),
				() => {
					frappe.prompt(
						[
							{
								fieldname: "reason",
								label: __("Amend Reason"),
								fieldtype: "Small Text",
								reqd: 1,
							},
						],
						values =>
							frappe.call({
								method:
									"healthcare.healthcare.bed_management.housekeeping_task.amend_cancelled_housekeeping_task",
								args: {
									name: frm.doc.name,
									reason: values.reason,
								},
								freeze: true,
								callback(r) {
									if (!r.exc && r.message) {
										frappe.set_route(
											"Form",
											"Bed Housekeeping Task",
											r.message,
										);
									}
								},
							}),
						__("Amend Cancelled Task"),
					);
				},
				__("Actions"),
			);
			return;
		}

		if (!ACTIVE.includes(frm.doc.status)) {
			return;
		}

		if (frm.doc.status === "Open") {
			frm.add_custom_button(__("Assign to Me"), () =>
				call_lifecycle("assign_housekeeping_task", frm),
			);
			if (user_may_assign_housekeeping_staff()) {
				frm.add_custom_button(
					__("Assign Worker"),
					() => {
						frappe.prompt(
							[
								{
									fieldname: "assigned_to",
									label: __("Assign To"),
									fieldtype: "Link",
									options: "User",
									reqd: 1,
								},
							],
							values =>
								call_lifecycle("assign_housekeeping_task", frm, {
									assigned_to: values.assigned_to,
								}),
							__("Assign Housekeeping"),
						);
					},
					__("Actions"),
				);
			}
		}

		if (user_may_assign_housekeeping_staff() && frm.doc.status === "Assigned") {
			frm.add_custom_button(
				__("Reassign Worker"),
				() => {
					frappe.prompt(
						[
							{
								fieldname: "assigned_to",
								label: __("Assign To"),
								fieldtype: "Link",
								options: "User",
								reqd: 1,
								default: frm.doc.assigned_to,
							},
						],
						values =>
							call_lifecycle("assign_housekeeping_task", frm, {
								assigned_to: values.assigned_to,
							}),
						__("Reassign Housekeeping"),
					);
				},
				__("Actions"),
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

		if (user_may_assign_housekeeping_staff() && ACTIVE.includes(frm.doc.status)) {
			frm.add_custom_button(
				__("Cancel Task"),
				() => {
					frappe.prompt(
						[
							{
								fieldname: "reason",
								label: __("Cancellation Reason"),
								fieldtype: "Small Text",
							},
						],
						values =>
							call_lifecycle("cancel_housekeeping_task", frm, {
								reason: values.reason,
							}),
						__("Cancel Housekeeping Task"),
					);
				},
				__("Actions"),
			);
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
