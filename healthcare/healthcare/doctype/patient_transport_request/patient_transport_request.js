// Copyright (c) 2025, Tacten and contributors

frappe.ui.form.on("Patient Transport Request", {
	refresh(frm) {
		if (frm.is_new()) {
			return;
		}
		const status = frm.doc.status;
		const can_act = !frm.doc.__islocal && !frappe.model.is_read_only(frm);

		frm.clear_custom_buttons();

		if (can_act && status === "Requested") {
			frm.add_custom_button(__("Start Transport"), () => {
				frm.call("start_transport_action").then(() => frm.reload_doc());
			});
			frm.add_custom_button(__("Mark Transport Complete"), () => {
				frm.call("complete_transport_action").then(() => frm.reload_doc());
			});
		}
		if (can_act && status === "In Transit") {
			frm.add_custom_button(__("Mark Transport Complete"), () => {
				frm.call("complete_transport_action").then(() => frm.reload_doc());
			});
		}
		if (can_act && status === "Transport Complete") {
			frappe.db
				.get_single_value(
					"Healthcare Settings",
					"require_transport_arrival_confirmation",
				)
				.then(required => {
					if (required) {
						frm.add_custom_button(__("Confirm Arrival"), () => {
							frm.call("confirm_arrival_action").then(() =>
								frm.reload_doc(),
							);
						});
					}
				});
		}
		if (
			can_act &&
			["Requested", "In Transit", "Transport Complete"].includes(status)
		) {
			frm.add_custom_button(__("Cancel"), () => {
				frappe.prompt(
					[
						{
							fieldname: "cancellation_reason",
							fieldtype: "Small Text",
							label: __("Reason"),
						},
					],
					values => {
						frm.call("cancel_transport_action", {
							cancellation_reason: values.cancellation_reason,
						}).then(() => frm.reload_doc());
					},
					__("Cancel transport"),
					__("Cancel"),
				);
			});
		}
	},
});
