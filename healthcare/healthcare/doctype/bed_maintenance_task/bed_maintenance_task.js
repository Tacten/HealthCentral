// Copyright (c) 2025, Tacten and contributors

const ACTIVE = ["Open", "In Progress", "Pending Return to Service"];
const MAINTENANCE_ADMIN_ASSIGN_ROLES = new Set([
	"Healthcare Administrator",
	"System Manager",
	"Nursing User",
]);

function user_may_confirm_return_to_service() {
	return frappe.user_roles.some(role => MAINTENANCE_ADMIN_ASSIGN_ROLES.has(role));
}

function user_may_assign_maintenance_staff() {
	return frappe.user_roles.some(role => MAINTENANCE_ADMIN_ASSIGN_ROLES.has(role));
}

function call_maintenance(method, frm, extra = {}) {
	return frappe.call({
		method: `healthcare.healthcare.bed_management.bed_maintenance.${method}`,
		args: { name: frm.doc.name, ...extra },
		freeze: true,
		callback() {
			frm.reload_doc();
		},
	});
}

frappe.ui.form.on("Bed Maintenance Task", {
	refresh(frm) {
		if (frm.is_new() || !ACTIVE.includes(frm.doc.status)) {
			return;
		}

		if (frm.doc.status === "Open") {
			frm.add_custom_button(__("Assign to Me"), () =>
				call_maintenance("assign_maintenance_task", frm),
			);
			if (user_may_assign_maintenance_staff()) {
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
								call_maintenance("assign_maintenance_task", frm, {
									assigned_to: values.assigned_to,
								}),
							__("Assign Maintenance"),
						);
					},
					__("Actions"),
				);
			}
			frm.add_custom_button(__("Begin Work"), () =>
				call_maintenance("begin_maintenance_work", frm),
			);
		}

		if (
			user_may_assign_maintenance_staff() &&
			["In Progress", "Pending Return to Service"].includes(frm.doc.status)
		) {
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
							call_maintenance("assign_maintenance_task", frm, {
								assigned_to: values.assigned_to,
							}),
						__("Reassign Maintenance"),
					);
				},
				__("Actions"),
			);
		}

		if (frm.doc.status === "In Progress") {
			frm.add_custom_button(__("Complete Maintenance Work"), () =>
				call_maintenance("complete_maintenance_work", frm),
			);
		}

		if (
			frm.doc.status === "Pending Return to Service" &&
			user_may_confirm_return_to_service()
		) {
			frm.add_custom_button(__("Confirm Return to Service"), () =>
				call_maintenance("confirm_return_to_service", frm),
			);
		}
	},
});
