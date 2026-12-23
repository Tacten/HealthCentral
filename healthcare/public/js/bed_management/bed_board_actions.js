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
			{
				fieldname: "oxygen_available",
				fieldtype: "Check",
				label: __("Oxygen available"),
				default: bed.oxygen_available ? 1 : 0,
			},
			{
				fieldname: "ventilator_available",
				fieldtype: "Check",
				label: __("Ventilator available"),
				default: bed.ventilator_available ? 1 : 0,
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
					oxygen_available: values.oxygen_available ? 1 : 0,
					ventilator_available: values.ventilator_available ? 1 : 0,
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

healthcare.bed_board_actions.prompt_add_bed = function (parent_ward, on_done) {
	frappe
		.xcall(
			"healthcare.healthcare.bed_management.bed_board_ops.get_inpatient_service_unit_types",
		)
		.then(types => {
			const type_options = (types || []).map(row => row.name).join("\n");
			if (!type_options) {
				frappe.msgprint(__("No inpatient bed types are configured."));
				return;
			}
			frappe.prompt(
				[
					{
						fieldname: "healthcare_service_unit_name",
						fieldtype: "Data",
						label: __("Bed name"),
						reqd: 1,
					},
					{
						fieldname: "service_unit_type",
						fieldtype: "Select",
						label: __("Bed type"),
						options: type_options,
						reqd: 1,
					},
					{
						fieldname: "bed_category",
						fieldtype: "Select",
						label: __("Bed Category"),
						options: "General\nICU\nIsolation\nStep-down",
						default: "General",
					},
					{
						fieldname: "oxygen_available",
						fieldtype: "Check",
						label: __("Oxygen available"),
					},
					{
						fieldname: "ventilator_available",
						fieldtype: "Check",
						label: __("Ventilator available"),
					},
				],
				values => {
					frappe.call({
						method: "healthcare.healthcare.bed_management.bed_board_ops.create_inpatient_bed_from_board",
						args: {
							parent_ward,
							healthcare_service_unit_name:
								values.healthcare_service_unit_name,
							service_unit_type: values.service_unit_type,
							bed_category: values.bed_category,
							oxygen_available: values.oxygen_available ? 1 : 0,
							ventilator_available: values.ventilator_available ? 1 : 0,
						},
						freeze: true,
						callback(r) {
							const created = r.message;
							frappe.show_alert({
								message: __("Bed {0} created", [
									frappe.utils.escape_html(created?.label || ""),
								]),
								indicator: "green",
							});
							on_done?.(created);
						},
					});
				},
				__("Add Inpatient Bed"),
				__("Create"),
			);
		});
};
