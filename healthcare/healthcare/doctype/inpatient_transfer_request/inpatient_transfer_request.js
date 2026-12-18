// Copyright (c) 2025, Tacten and contributors

frappe.ui.form.on("Inpatient Transfer Request", {
	refresh(frm) {
		const refresh = () => frm.reload_doc();
		if (frm.doc.status === "Pending Approval") {
			frm.add_custom_button(__("Approve"), () =>
				healthcare.transfer_workflow.approve(frm.doc.name, refresh),
			).addClass("btn-primary");
			frm.add_custom_button(__("Reject"), () =>
				healthcare.transfer_workflow.reject(frm.doc.name, refresh),
			);
			frm.add_custom_button(__("Cancel"), () =>
				healthcare.transfer_workflow.cancel(frm.doc.name, refresh),
			);
		}
		if (frm.doc.status === "Pending Arrival") {
			frm.add_custom_button(__("Confirm Arrival"), () =>
				healthcare.transfer_workflow.confirm_arrival(frm.doc.name, refresh),
			).addClass("btn-primary");
			frm.add_custom_button(__("Cancel"), () =>
				healthcare.transfer_workflow.cancel(frm.doc.name, refresh),
			);
		}
	},
});
