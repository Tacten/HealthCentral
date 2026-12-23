frappe.provide("healthcare.bed_board_actions");

healthcare.bed_board_actions.prompt_block = function (service_unit, on_done) {
	frappe.prompt(
		{ fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1 },
		values => {
			frappe.call({
				method: "healthcare.healthcare.bed_management.bed_block.block_bed",
				args: { service_unit, reason: values.reason },
				freeze: true,
				callback() {
					on_done?.();
				},
			});
		},
		__("Block Bed"),
		__("Block"),
	);
};

healthcare.bed_board_actions.prompt_unblock = function (service_unit, on_done) {
	frappe.prompt(
		{ fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1 },
		values => {
			frappe.call({
				method: "healthcare.healthcare.bed_management.bed_block.unblock_bed",
				args: { service_unit, reason: values.reason },
				freeze: true,
				callback() {
					on_done?.();
				},
			});
		},
		__("Unblock Bed"),
		__("Unblock"),
	);
};

healthcare.bed_board_actions.prompt_maintenance = function (service_unit, on_done) {
	frappe.prompt(
		[
			{
				fieldname: "reason",
				fieldtype: "Small Text",
				label: __("Reason"),
				reqd: 1,
			},
			{
				fieldname: "expected_end_on",
				fieldtype: "Datetime",
				label: __("Expected End"),
			},
		],
		values => {
			frappe.call({
				method: "healthcare.healthcare.bed_management.bed_block.start_maintenance_hold",
				args: {
					service_unit,
					reason: values.reason,
					expected_end_on: values.expected_end_on,
				},
				freeze: true,
				callback(r) {
					on_done?.();
					if (r.message) {
						frappe.show_alert({
							message: __("Maintenance task created"),
							indicator: "green",
						});
					}
				},
			});
		},
		__("Start Maintenance"),
		__("Start"),
	);
};

healthcare.bed_board_actions.prompt_edit_attributes = function (bed, on_done) {
	frappe.prompt(
		[
			{
				fieldname: "bed_category",
				fieldtype: "Select",
				label: __("Bed Category"),
				options: "General\nICU\nIsolation\nStep-down",
				default: bed.bed_category || "General",
			},
			{
				fieldname: "isolation_level",
				fieldtype: "Select",
				label: __("Isolation Level"),
				options: "None\nContact\nDroplet\nAirborne",
				default: bed.isolation_level || "None",
			},
			{
				fieldname: "gender_suitability",
				fieldtype: "Select",
				label: __("Gender Suitability"),
				options: "Any\nMale\nFemale",
				default: bed.gender_suitability || "Any",
			},
		],
		values => {
			frappe.call({
				method: "healthcare.healthcare.bed_management.bed_unit_policy.update_inpatient_bed_attributes",
				args: {
					service_unit: bed.service_unit,
					bed_category: values.bed_category,
					isolation_level: values.isolation_level,
					gender_suitability: values.gender_suitability,
				},
				freeze: true,
				callback() {
					frappe.show_alert({
						message: __("Bed attributes updated"),
						indicator: "green",
					});
					on_done?.();
				},
			});
		},
		__("Edit Bed Attributes"),
		__("Save"),
	);
};

healthcare.bed_board_actions.open_reservation_form = function (service_unit) {
	frappe.new_doc("Bed Reservation", {
		service_unit,
	});
};
