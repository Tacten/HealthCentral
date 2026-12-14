// Copyright (c) 2025, Tacten and contributors

frappe.ui.form.on("Inpatient Transfer Request", {
	refresh(frm) {
		if (frm.doc.status === "Pending Approval") {
			frm.add_custom_button(__("Approve"), () => frm.call("approve")).addClass(
				"btn-primary",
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
						frm.call("reject", {
							rejection_reason: values.rejection_reason,
						}),
					__("Reject Transfer"),
					__("Reject"),
				);
			});
		}
		if (frm.doc.status === "Pending Arrival") {
			frm.add_custom_button(__("Confirm Arrival"), () => frm.call("confirm_arrival")).addClass(
				"btn-primary",
			);
		}
	},
});
