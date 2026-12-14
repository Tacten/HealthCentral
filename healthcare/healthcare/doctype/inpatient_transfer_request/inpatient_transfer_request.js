// Copyright (c) 2025, Tacten and contributors

function reload_transfer_request(frm) {
	return frm.reload_doc();
}

frappe.ui.form.on("Inpatient Transfer Request", {
	refresh(frm) {
		if (frm.doc.status === "Pending Approval") {
			frm.add_custom_button(__("Approve"), () =>
				frm.call("approve").then(() => reload_transfer_request(frm)),
			).addClass("btn-primary");
			frm.add_custom_button(__("Cancel"), () =>
				frm.call("cancel").then(() => reload_transfer_request(frm)),
			);
			frm.add_custom_button(__("Reject"), () => {
				frappe.prompt(
					{
						fieldname: "rejection_reason",
						fieldtype: "Small Text",
						label: __("Rejection Reason"),
						reqd: 1,
					},
					values =>
						frm
							.call("reject", {
								rejection_reason: values.rejection_reason,
							})
							.then(() => reload_transfer_request(frm)),
					__("Reject Transfer"),
					__("Reject"),
				);
			});
		}
		if (frm.doc.status === "Pending Arrival") {
			frm.add_custom_button(__("Confirm Arrival"), () =>
				frm.call("confirm_arrival").then(() => reload_transfer_request(frm)),
			).addClass("btn-primary");
			frm.add_custom_button(__("Cancel"), () =>
				frm.call("cancel").then(() => reload_transfer_request(frm)),
			);
		}
	},
});
