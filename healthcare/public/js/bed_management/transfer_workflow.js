// Copyright (c) 2025, Tacten and contributors

frappe.provide("healthcare.transfer_workflow");

const TRANSFER_REQUEST_DOCTYPE = "Inpatient Transfer Request";

function call_transfer_method(request_name, method, args = {}) {
	// run_doc_method needs a loaded document; doctype+name alone leaves docs null on v16.
	return frappe.db.get_doc(TRANSFER_REQUEST_DOCTYPE, request_name).then(doc =>
		frappe.call({
			method,
			doc,
			args,
			freeze: true,
			freeze_message: __("Updating transfer request…"),
		}),
	);
}

function prompt_rejection_reason() {
	return new Promise(resolve => {
		frappe.prompt(
			{
				fieldname: "rejection_reason",
				fieldtype: "Small Text",
				label: __("Rejection Reason"),
				reqd: 1,
			},
			values => resolve((values.rejection_reason || "").trim()),
			__("Reject Transfer"),
			__("Reject"),
		);
	});
}

function prompt_optional_cancellation_reason() {
	return new Promise(resolve => {
		frappe.prompt(
			{
				fieldname: "cancellation_reason",
				fieldtype: "Small Text",
				label: __("Cancellation Reason"),
			},
			values => resolve((values.cancellation_reason || "").trim() || null),
			__("Cancel Transfer Request"),
			__("Cancel"),
		);
	});
}

function prompt_arrival_check_in() {
	return new Promise(resolve => {
		frappe.prompt(
			{
				fieldname: "check_in",
				fieldtype: "Datetime",
				label: __("Arrival Check In"),
				default: frappe.datetime.now_datetime(),
			},
			values => resolve(values.check_in || null),
			__("Confirm Arrival"),
			__("Confirm"),
		);
	});
}

healthcare.transfer_workflow.approve = function (request_name, on_done) {
	return call_transfer_method(request_name, "approve").then(() => {
		frappe.show_alert({ message: __("Transfer approved"), indicator: "green" });
		on_done?.();
	});
};

healthcare.transfer_workflow.reject = function (request_name, on_done) {
	return prompt_rejection_reason().then(reason => {
		if (!reason) {
			return;
		}
		return call_transfer_method(request_name, "reject", {
			rejection_reason: reason,
		}).then(() => {
			frappe.show_alert({
				message: __("Transfer rejected"),
				indicator: "orange",
			});
			on_done?.();
		});
	});
};

healthcare.transfer_workflow.confirm_arrival = function (request_name, on_done) {
	return prompt_arrival_check_in().then(check_in => {
		const args = check_in ? { check_in } : {};
		return call_transfer_method(request_name, "confirm_arrival", args).then(() => {
			frappe.show_alert({
				message: __("Arrival confirmed"),
				indicator: "green",
			});
			on_done?.();
		});
	});
};

healthcare.transfer_workflow.cancel = function (request_name, on_done) {
	return prompt_optional_cancellation_reason().then(reason => {
		const args = reason ? { cancellation_reason: reason } : {};
		return call_transfer_method(request_name, "cancel", args).then(() => {
			frappe.show_alert({
				message: __("Transfer request cancelled"),
				indicator: "grey",
			});
			on_done?.();
		});
	});
};

healthcare.transfer_workflow.run_action = function (request_name, action, on_done) {
	const handlers = {
		approve: healthcare.transfer_workflow.approve,
		reject: healthcare.transfer_workflow.reject,
		confirm_arrival: healthcare.transfer_workflow.confirm_arrival,
		cancel: healthcare.transfer_workflow.cancel,
	};
	const handler = handlers[action];
	if (!handler) {
		return;
	}
	return handler(request_name, on_done);
};

healthcare.transfer_workflow.status_label = function (status) {
	const labels = {
		"Pending Approval": __("Pending Approval"),
		"Pending Arrival": __("Pending Arrival"),
	};
	return labels[status] || status;
};

healthcare.transfer_workflow.open_history = function (inpatient_record) {
	frappe.route_options = { inpatient_record };
	frappe.set_route("List", "Inpatient Transfer History");
};

healthcare.transfer_workflow.refresh_inpatient_record = function (frm) {
	if (frm.is_new() || frm.doc.status !== "Admitted") {
		frm.dashboard.set_headline("");
		return;
	}

	frappe
		.xcall(
			"healthcare.healthcare.bed_management.transfer_approval.get_patient_pending_transfer",
			{ inpatient_record: frm.doc.name },
		)
		.then(row => {
			const group = __("Pending Transfer");
			if (!row) {
				frm.dashboard.set_headline("");
				return;
			}

			const status = healthcare.transfer_workflow.status_label(row.status);
			const requested = row.requested_on
				? frappe.datetime.str_to_user(row.requested_on)
				: "";
			const request_link = `/app/inpatient-transfer-request/${encodeURIComponent(
				row.name,
			)}`;
			frm.dashboard.set_headline(
				`<span class="indicator-pill orange filterable ellipsis">${__(
					"Pending transfer",
				)}</span>
				<a href="${request_link}">${frappe.utils.escape_html(row.name)}</a>:
				${frappe.utils.escape_html(row.from_service_unit)} → ${frappe.utils.escape_html(
					row.to_service_unit,
				)}
				· ${frappe.utils.escape_html(status)}
				· ${__("Requested")} ${frappe.utils.escape_html(requested)}`,
			);

			const refresh = () => {
				frm.reload_doc();
				healthcare.transfer_workflow.refresh_inpatient_record(frm);
			};

			if (row.can_approve) {
				frm.add_custom_button(
					__("Approve"),
					() => healthcare.transfer_workflow.approve(row.name, refresh),
					group,
				);
			}
			if (row.can_reject) {
				frm.add_custom_button(
					__("Reject"),
					() => healthcare.transfer_workflow.reject(row.name, refresh),
					group,
				);
			}
			if (row.can_confirm_arrival) {
				frm.add_custom_button(
					__("Confirm Arrival"),
					() =>
						healthcare.transfer_workflow.confirm_arrival(row.name, refresh),
					group,
				);
			}
			if (row.can_cancel) {
				frm.add_custom_button(
					__("Cancel"),
					() => healthcare.transfer_workflow.cancel(row.name, refresh),
					group,
				);
			}
		});
};
