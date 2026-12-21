// Copyright (c) 2018, Frappe Technologies Pvt. Ltd. and contributors
// For license information, please see license.txt

frappe.ui.form.on('Healthcare Service Unit', {
	onload: function(frm) {
		frm.list_route = 'Tree/Healthcare Service Unit';

		// get query select healthcare service unit
		frm.fields_dict['parent_healthcare_service_unit'].get_query = function(doc) {
			return {
				filters: [
					['Healthcare Service Unit', 'is_group', '=', 1],
					['Healthcare Service Unit', 'name', '!=', doc.healthcare_service_unit_name]
				]
			};
		};
	},
	refresh: function(frm) {
		frm.toggle_display(['address_html', 'contact_html'], !frm.is_new());

		if (!frm.is_new()) {
			frappe.contacts.render_address_and_contact(frm);
			frappe.dynamic_link = {doc: frm.doc, fieldname: 'name', doctype: 'Healthcare Service Unit'}
		} else {
			frappe.contacts.clear_address_and_contact(frm);
		}

		frm.trigger('set_root_readonly');
		frm.set_df_property('service_unit_type', 'reqd', 1);
		frm.add_custom_button(__('Healthcare Service Unit Tree'), function() {
			frappe.set_route('Tree', 'Healthcare Service Unit');
		});

		frm.set_query('warehouse', function() {
			return {
				filters: {
					'company': frm.doc.company
				}
			};
		});

		if (frm.doc.inpatient_occupancy && !frm.doc.is_group && !frm.is_new()) {
			frappe
				.xcall('healthcare.healthcare.bed_management.bed_block.get_bed_management_toolbar', {
					service_unit: frm.doc.name,
				})
				.then(toolbar => {
					if (!toolbar) {
						return;
					}
					if (toolbar.start_maintenance) {
						frm.add_custom_button(
							__('Start Maintenance'),
							() => {
								frappe.prompt(
									[
										{
											fieldname: 'reason',
											fieldtype: 'Small Text',
											label: __('Reason'),
											reqd: 1,
										},
										{
											fieldname: 'expected_end_on',
											fieldtype: 'Datetime',
											label: __('Expected End'),
										},
									],
									values => {
										frappe.call({
											method:
												'healthcare.healthcare.bed_management.bed_block.start_maintenance_hold',
											args: {
												service_unit: frm.doc.name,
												reason: values.reason,
												expected_end_on: values.expected_end_on,
											},
											freeze: true,
											callback(r) {
												frm.reload_doc();
												if (r.message) {
													frappe.set_route('Form', 'Bed Maintenance Task', r.message);
												}
											},
										});
									},
									__('Start Maintenance'),
									__('Start'),
								);
							},
							__('Bed Management'),
						);
					}
					if (toolbar.block_bed) {
						frm.add_custom_button(__('Block Bed'), () => {
							frappe.prompt(
								{ fieldname: 'reason', fieldtype: 'Small Text', label: __('Reason'), reqd: 1 },
								values => {
									frappe.call({
										method: 'healthcare.healthcare.bed_management.bed_block.block_bed',
										args: { service_unit: frm.doc.name, reason: values.reason },
										callback: () => frm.reload_doc(),
									});
								},
								__('Block Bed'),
								__('Block'),
							);
						});
					}
					if (toolbar.unblock_bed) {
						frm.add_custom_button(__('Unblock Bed'), () => {
							frappe.prompt(
								{ fieldname: 'reason', fieldtype: 'Small Text', label: __('Reason'), reqd: 1 },
								values => {
									frappe.call({
										method: 'healthcare.healthcare.bed_management.bed_block.unblock_bed',
										args: { service_unit: frm.doc.name, reason: values.reason },
										callback: () => frm.reload_doc(),
									});
								},
								__('Unblock Bed'),
								__('Unblock'),
							);
						});
					}
				});
		}

		frm.trigger('update_bed_operational_readiness_help');
	},
	update_bed_operational_readiness_help(frm) {
		if (!frm.doc.inpatient_occupancy || frm.doc.is_group) {
			return;
		}
		const physically_occupied = frm.doc.occupancy_status === 'Occupied';
		const empty_help = __(
			'Whether the bed may be offered for allocation (separate from physical occupancy on the stay).',
		);
		const occupied_help = __(
			'Occupancy Status shows who is in the bed. Operational readiness is not updated on admit; it still controls reservations, cleaning, maintenance, and blocking when the bed is empty. While Occupancy Status is Occupied, the bed is not offered for new admissions even if this field says Vacant.',
		);
		frm.set_df_property(
			'operational_readiness',
			'description',
			physically_occupied ? occupied_help : empty_help,
		);
	},
	set_root_readonly: function(frm) {
		// read-only for root healthcare service unit
		frm.set_intro('');
		if (!frm.is_new() && !frm.doc.parent_healthcare_service_unit) {
			frm.set_read_only();
			frm.set_intro(__('This is a root healthcare service unit and cannot be edited.'), true);
		}
	},
	allow_appointments: function(frm) {
		if (!frm.doc.allow_appointments) {
			frm.set_value('overlap_appointments', false);
		}
	},
	is_group: function(frm) {
		if (frm.doc.is_group == 1) {
			frm.set_value('allow_appointments', false);
			frm.set_df_property('service_unit_type', 'reqd', 0);
		}
		else {
			frm.set_df_property('service_unit_type', 'reqd', 1);
		}
	},
	overlap_appointments: function(frm) {
		if (frm.doc.overlap_appointments == 0) {
			frm.set_value('service_unit_capacity', '');
		}
	}
});


frappe.ui.form.on('Healthcare Service Unit', 'parent_healthcare_service_unit', function(frm) {
	if (!frm.doc.parent_healthcare_service_unit) {
	    frm.set_intro(__('This is a root healthcare service unit and cannot be edited.'), true);
	    frm.set_read_only();
	    frm.disable_save();
	} else {
	    frm.set_intro('');
	    frm.perm = frappe.perm.get_perm(frm.doc.doctype);
	    frm.enable_save();
	}
});
