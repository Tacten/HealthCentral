// Copyright (c) 2025, Tacten and contributors

const ACTIVE = ["Open", "In Progress", "Pending Return to Service"];

function call_maintenance(method, frm) {
	return frappe.call({
		method: `healthcare.healthcare.bed_management.bed_maintenance.${method}`,
		args: { name: frm.doc.name },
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
				frappe.call({
					method: "healthcare.healthcare.bed_management.bed_maintenance.assign_maintenance_task",
					args: { name: frm.doc.name },
					freeze: true,
					callback() {
						frm.reload_doc();
					},
				}),
			);
			frm.add_custom_button(__("Begin Work"), () =>
				call_maintenance("begin_maintenance_work", frm),
			);
		}

		if (frm.doc.status === "In Progress") {
			frm.add_custom_button(__("Complete Maintenance Work"), () =>
				call_maintenance("complete_maintenance_work", frm),
			);
		}

		if (frm.doc.status === "Pending Return to Service") {
			frm.add_custom_button(__("Confirm Return to Service"), () =>
				call_maintenance("confirm_return_to_service", frm),
			);
		}
	},
});
