frappe.pages["inpatient-bed-board"].on_page_load = function (wrapper) {
	frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Inpatient Bed Board"),
		single_column: true,
	});

	wrapper.bed_board = new InpatientBedBoard(wrapper);
	$(wrapper).bind("show", () => wrapper.bed_board.show());
};

frappe.pages["inpatient-bed-board"].on_page_hide = function (wrapper) {
	wrapper.bed_board?.on_page_hide();
};

class InpatientBedBoard {
	constructor(wrapper) {
		this.wrapper = $(wrapper);
		this.page = wrapper.page;
		this.main_section = this.wrapper.find(".layout-main-section");
		this.refresh_interval_ms = 60000;
		this.refresh_timer = null;
		this.ward = null;
		this.board_request_id = 0;
	}

	show() {
		frappe.breadcrumbs.add("Healthcare");
		this.page.set_title(__("Inpatient Bed Board"));
		this.page.clear_primary_action();
		this.page.set_primary_action(__("Refresh"), () => this.load_board(), "refresh");
		this.main_section.empty();
		this.render_shell();
		this.load_context();
	}

	on_page_hide() {
		if (this.refresh_timer) {
			clearInterval(this.refresh_timer);
			this.refresh_timer = null;
		}
	}

	render_shell() {
		this.main_section.append(`
			<div class="bed-board-toolbar">
				<div class="ward-field" data-field="ward"></div>
			</div>
			<div class="bed-board-summary" data-field="summary"></div>
			<div class="bed-board-grid" data-field="grid"></div>
		`);
		this.ward_control = frappe.ui.form.make_control({
			parent: this.main_section.find('[data-field="ward"]'),
			df: {
				fieldtype: "Select",
				label: __("Ward"),
				fieldname: "ward",
				options: [],
				change: () => {
					this.ward = this.ward_control.get_value();
					this.load_board();
				},
			},
		});
		this.ward_control.refresh();
	}

	load_context() {
		frappe
			.xcall("healthcare.healthcare.api.bed_board.get_bed_board_context")
			.then(context => {
				this.refresh_interval_ms =
					(context.refresh_interval_seconds || 60) * 1000;
				const options = (context.wards || []).map(ward => ({
					label: ward.label || ward.name,
					value: ward.name,
				}));
				this.ward_control.df.options = options.map(o => o.value).join("\n");
				this.ward_control.refresh();
				if (!context.may_pick_ward && options.length === 1) {
					this.ward_control.set_read_only(true);
				}
				const initial =
					context.default_ward || (options[0] && options[0].value);
				if (initial) {
					this.ward_control.set_value(initial);
				}
				if (this.refresh_timer) {
					clearInterval(this.refresh_timer);
				}
				this.refresh_timer = setInterval(
					() => this.load_board(),
					this.refresh_interval_ms,
				);
			});
	}

	load_board() {
		const ward = this.ward || this.ward_control.get_value();
		if (!ward) {
			return;
		}
		this.ward = ward;
		const request_id = ++this.board_request_id;
		frappe
			.xcall("healthcare.healthcare.api.bed_board.get_bed_board", { ward })
			.then(data => {
				if (request_id !== this.board_request_id) {
					return;
				}
				if (ward !== this.ward_control.get_value()) {
					return;
				}
				this.render_summary(data.summary || {});
				this.render_grid(data.beds || []);
			});
	}

	render_summary(summary) {
		const container = this.main_section.find('[data-field="summary"]');
		container.empty();
		const pills = [
			{ label: __("Total beds"), value: summary.total || 0 },
			{
				label: __("Physically occupied"),
				value: summary.physically_occupied || 0,
			},
		];
		const by_state = summary.by_operational_readiness || {};
		Object.keys(by_state).forEach(state => {
			pills.push({ label: state, value: by_state[state] });
		});
		pills.forEach(pill => {
			container.append(
				`<span class="summary-pill"><strong>${frappe.utils.escape_html(
					String(pill.value),
				)}</strong> ${frappe.utils.escape_html(pill.label)}</span>`,
			);
		});
	}

	render_grid(beds) {
		const grid = this.main_section.find('[data-field="grid"]');
		grid.empty();
		beds.forEach(bed => {
			const occ = bed.occupancy;
			let occupancy_html = `<div class="occupancy text-muted">${__(
				"Vacant",
			)}</div>`;
			if (occ && occ.phi_visible && occ.inpatient_record) {
				const scheduled = occ.discharge_scheduled
					? `<span class="badge badge-warning" style="margin-left: 6px;">${__(
							"Discharge Scheduled",
					  )}</span>`
					: "";
				occupancy_html = `
					<div class="occupancy">
						<a href="/app/inpatient-record/${encodeURIComponent(occ.inpatient_record)}">
							${frappe.utils.escape_html(occ.patient_name || occ.patient)}
						</a>${scheduled}
					</div>`;
			} else if (occ && occ.occupied) {
				occupancy_html = `<div class="occupancy text-muted">${__(
					"Occupied",
				)}</div>`;
			}
			grid.append(`
				<div class="bed-board-card">
					<div class="bed-label">
						<a href="/app/healthcare-service-unit/${encodeURIComponent(bed.service_unit)}">
							${frappe.utils.escape_html(bed.label)}
						</a>
					</div>
					<div class="readiness">${frappe.utils.escape_html(bed.operational_readiness)}</div>
					${
						bed.block_reason
							? `<div class="block-reason text-muted small">${frappe.utils.escape_html(
									bed.block_reason,
							  )}</div>`
							: ""
					}
					${occupancy_html}
				</div>
			`);
		});
	}
}
