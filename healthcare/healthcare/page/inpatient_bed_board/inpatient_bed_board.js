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

const PHYSICAL_OCCUPIED_INDICATOR = "cyan";

const READINESS_ORDER = [
	"Vacant",
	"Ready for allocation",
	"Occupied",
	"Reserved",
	"Cleaning",
	"Maintenance",
	"Blocked",
	"Held for return",
];

const READINESS_INDICATOR = {
	Vacant: "green",
	"Ready for allocation": "blue",
	Occupied: PHYSICAL_OCCUPIED_INDICATOR,
	Reserved: "orange",
	Cleaning: "yellow",
	Maintenance: "red",
	Blocked: "red",
	"Held for return": "purple",
};

const LEGEND_ITEMS = [
	{ label: __("Vacant"), color: "green" },
	{ label: __("Ready for allocation"), color: "blue" },
	{ label: __("Reserved"), color: "orange" },
	{ label: __("Cleaning"), color: "yellow" },
	{ label: __("Maintenance"), color: "red" },
	{ label: __("Occupied (patient in bed)"), color: PHYSICAL_OCCUPIED_INDICATOR },
];

class InpatientBedBoard {
	constructor(wrapper) {
		this.wrapper = $(wrapper);
		this.page = wrapper.page;
		this.main_section = this.wrapper.find(".layout-main-section");
		this.refresh_interval_ms = 60000;
		this.refresh_timer = null;
		this.ward = null;
		this.allWardsKey = null;
		this.board_request_id = 0;
		this.selected_bed = null;
		this.board_meta = {};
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
			<div class="bed-board-page">
				<div class="bed-board-filters standard-filter-section">
					<div class="bed-board-filter-field" data-field="ward"></div>
					<div class="bed-board-meta text-muted small" data-field="meta"></div>
				</div>
				<div class="bed-board-legend" data-field="legend"></div>
				<div class="bed-board-actions hidden" data-field="actions" role="toolbar"></div>
				<div class="bed-board-pending-transfers" data-field="pending_transfers"></div>
				<div class="bed-board-summary" data-field="summary"></div>
				<div class="bed-board-grid" data-field="grid"></div>
			</div>
		`);
		this.ward_control = frappe.ui.form.make_control({
			parent: this.main_section.find('[data-field="ward"]'),
			df: {
				fieldtype: "Select",
				label: __("Ward filter"),
				fieldname: "ward",
				description: __("Choose all inpatient beds or a specific ward."),
				options: [],
				change: () => {
					this.ward = this.ward_control.get_value();
					this.sync_create_bed_action();
					this.load_board();
				},
			},
		});
		this.ward_control.refresh();
		this.render_legend();
	}

	render_legend() {
		const container = this.main_section.find('[data-field="legend"]');
		const items = LEGEND_ITEMS.map(
			item => `<span class="indicator-pill ${
				item.color
			} filterable no-indicator-dot bed-board-legend__item">
				${frappe.utils.escape_html(item.label)}
			</span>`,
		).join("");
		container.html(`
			<span class="bed-board-legend__title text-muted small">${__(
				"Colour key — operational readiness; cyan Occupied when a patient is in the bed.",
			)}</span>
			<div class="bed-board-legend__items">${items}</div>
		`);
	}

	patch_all_wards_option_label() {
		if (!this.allWardsKey) {
			return;
		}
		const $input = this.ward_control.$input;
		if (!$input || !$input.length) {
			return;
		}
		$input
			.find(`option[value="${this.allWardsKey}"]`)
			.text(__("All inpatient beds"));
	}

	load_context() {
		frappe
			.xcall("healthcare.healthcare.api.bed_board.get_bed_board_context")
			.then(context => {
				this.board_meta = context || {};
				this.refresh_interval_ms =
					(context.refresh_interval_seconds || 60) * 1000;
				this.allWardsKey = context.all_wards_key || "__ALL__";
				const ward_values = (context.wards || []).map(ward => ward.name);
				const option_values = [this.allWardsKey, ...ward_values];
				this.ward_control.df.options = option_values.join("\n");
				this.ward_control.refresh();
				this.patch_all_wards_option_label();
				if (!context.may_pick_ward && ward_values.length === 1) {
					this.ward_control.set_read_only(true);
				}
				const initial =
					context.default_ward ||
					(ward_values.length ? this.allWardsKey : null);
				if (initial) {
					this.ward_control.set_value(initial);
				} else {
					this.render_empty_ward();
				}
				if (this.refresh_timer) {
					clearInterval(this.refresh_timer);
				}
				this.refresh_timer = setInterval(
					() => this.load_board(),
					this.refresh_interval_ms,
				);
				this.sync_create_bed_action();
			});
	}

	sync_create_bed_action() {
		const ward = this.ward || this.ward_control?.get_value();
		const may_create = this.board_meta?.may_create_inpatient_bed;
		const ward_specific = ward && ward !== this.allWardsKey;
		if (may_create && ward_specific) {
			this.page.set_secondary_action(
				__("Add bed"),
				() => {
					healthcare.bed_board_actions.prompt_add_bed(ward, () =>
						this.load_board(),
					);
				},
				"add",
			);
		} else {
			this.page.clear_secondary_action();
		}
	}

	load_board() {
		const ward = this.ward || this.ward_control.get_value();
		if (!ward) {
			this.render_empty_ward();
			return;
		}
		this.ward = ward;
		const request_id = ++this.board_request_id;
		this.set_loading(true);
		frappe
			.xcall("healthcare.healthcare.api.bed_board.get_bed_board", { ward })
			.then(data => {
				if (request_id !== this.board_request_id) {
					return;
				}
				if (ward !== this.ward_control.get_value()) {
					return;
				}
				this.set_loading(false);
				this.set_meta_updated();
				this.render_pending_transfers(data.pending_transfers || []);
				this.render_summary(data.summary || {});
				this.render_grid(data.beds || []);
				this.sync_selected_bed(data.beds || []);
			})
			.catch(() => {
				if (request_id === this.board_request_id) {
					this.set_loading(false);
				}
			});
	}

	set_loading(loading) {
		this.main_section
			.find('[data-field="grid"]')
			.toggleClass("bed-board-grid--loading", loading);
	}

	set_meta_updated() {
		const meta = this.main_section.find('[data-field="meta"]');
		const time = frappe.datetime.str_to_user(frappe.datetime.now_datetime());
		meta.text(
			__("Auto-refresh every {0} s · Last updated {1}", [
				Math.round(this.refresh_interval_ms / 1000),
				time,
			]),
		);
	}

	render_empty_ward() {
		this.main_section.find('[data-field="summary"]').empty();
		this.main_section.find('[data-field="pending_transfers"]').empty();
		const grid = this.main_section.find('[data-field="grid"]');
		grid.empty()
			.removeClass("bed-board-grid--loading")
			.append(
				`<div class="bed-board-empty text-muted">${__(
					"No ward is available for your account.",
				)}</div>`,
			);
	}

	readiness_indicator(state) {
		return READINESS_INDICATOR[state] || "gray";
	}

	card_border_class(bed) {
		return this.readiness_indicator(
			bed.display_readiness || bed.operational_readiness || "Vacant",
		);
	}

	is_all_wards_view() {
		return this.ward === this.allWardsKey;
	}

	render_pending_transfers(transfers) {
		const container = this.main_section.find('[data-field="pending_transfers"]');
		container.empty();
		if (!transfers.length) {
			return;
		}

		const title =
			this.ward === this.allWardsKey
				? __("Pending transfers (all wards you can access)")
				: __("Pending transfers");

		const rows = transfers
			.map(row => this.render_pending_transfer_row(row))
			.join("");

		container.append(`
			<section class="bed-board-pending" aria-label="${frappe.utils.escape_html(title)}">
				<h4 class="bed-board-pending__title">${frappe.utils.escape_html(title)}</h4>
				<div class="bed-board-pending__table-wrap">
					<table class="bed-board-pending__table table table-bordered">
						<thead>
							<tr>
								<th>${__("Patient")}</th>
								<th>${__("From")}</th>
								<th>${__("To")}</th>
								<th>${__("Requested")}</th>
								<th>${__("Status")}</th>
								<th>${__("Actions")}</th>
							</tr>
						</thead>
						<tbody>${rows}</tbody>
					</table>
				</div>
			</section>
		`);

		container.find("[data-transfer-action]").on("click", event => {
			const button = event.currentTarget;
			const request_name = button.getAttribute("data-request-name");
			const action = button.getAttribute("data-transfer-action");
			if (!request_name || !action) {
				return;
			}
			healthcare.transfer_workflow.run_action(request_name, action, () =>
				this.load_board(),
			);
		});
	}

	render_pending_transfer_row(row) {
		let patient_cell;
		if (row.phi_visible && row.inpatient_record) {
			patient_cell = `<a href="/app/inpatient-record/${encodeURIComponent(
				row.inpatient_record,
			)}">${frappe.utils.escape_html(row.patient_name || row.patient)}</a>`;
		} else if (row.phi_visible) {
			patient_cell = frappe.utils.escape_html(
				row.patient_name || row.patient || __("Patient"),
			);
		} else {
			patient_cell = `<span class="text-muted">${__("Patient")}</span>`;
		}

		const requested = row.requested_on
			? frappe.datetime.str_to_user(row.requested_on)
			: "";
		const status = healthcare.transfer_workflow.status_label(row.status);
		const request_link = `<a class="text-muted small" href="/app/inpatient-transfer-request/${encodeURIComponent(
			row.name,
		)}">${frappe.utils.escape_html(row.name)}</a>`;

		const actions = [];
		if (row.can_approve) {
			actions.push(
				`<button type="button" class="btn btn-xs btn-primary" data-transfer-action="approve" data-request-name="${frappe.utils.escape_html(
					row.name,
				)}">${__("Approve")}</button>`,
			);
		}
		if (row.can_reject) {
			actions.push(
				`<button type="button" class="btn btn-xs btn-default" data-transfer-action="reject" data-request-name="${frappe.utils.escape_html(
					row.name,
				)}">${__("Reject")}</button>`,
			);
		}
		if (row.can_confirm_arrival) {
			actions.push(
				`<button type="button" class="btn btn-xs btn-primary" data-transfer-action="confirm_arrival" data-request-name="${frappe.utils.escape_html(
					row.name,
				)}">${__("Confirm Arrival")}</button>`,
			);
		}
		if (row.can_cancel) {
			actions.push(
				`<button type="button" class="btn btn-xs btn-default" data-transfer-action="cancel" data-request-name="${frappe.utils.escape_html(
					row.name,
				)}">${__("Cancel")}</button>`,
			);
		}

		const actions_html = actions.length
			? `<div class="bed-board-pending__actions">${actions.join("")}</div>`
			: `<span class="text-muted small">${__("View only")}</span>`;

		return `<tr>
			<td>${patient_cell}</td>
			<td>${frappe.utils.escape_html(row.from_service_unit)}</td>
			<td>${frappe.utils.escape_html(row.to_service_unit)}</td>
			<td>${frappe.utils.escape_html(requested)}<div>${request_link}</div></td>
			<td>${frappe.utils.escape_html(status)}</td>
			<td>${actions_html}</td>
		</tr>`;
	}

	render_summary(summary) {
		const container = this.main_section.find('[data-field="summary"]');
		container.empty();

		const primary = [
			{ label: __("Total beds"), value: summary.total || 0 },
			{
				label: __("Physically occupied"),
				value: summary.physically_occupied || 0,
			},
		];

		const primary_html = primary
			.map(
				metric => `
			<div class="bed-board-stat">
				<div class="bed-board-stat__value">${frappe.utils.escape_html(
					String(metric.value),
				)}</div>
				<div class="bed-board-stat__label">${frappe.utils.escape_html(metric.label)}</div>
			</div>`,
			)
			.join("");

		const by_state = summary.by_operational_readiness || {};
		const states = [
			...READINESS_ORDER.filter(state => by_state[state]),
			...Object.keys(by_state).filter(state => !READINESS_ORDER.includes(state)),
		];

		const breakdown_html = states
			.map(state => {
				const color = this.readiness_indicator(state);
				return `<span class="indicator-pill ${color} filterable no-indicator-dot">
					${frappe.utils.escape_html(String(by_state[state]))}
					<span class="bed-board-pill-label">${frappe.utils.escape_html(state)}</span>
				</span>`;
			})
			.join("");

		container.append(`
			<div class="bed-board-summary__primary">${primary_html}</div>
			<div class="bed-board-summary__breakdown">${breakdown_html}</div>
		`);
	}

	format_elapsed(seconds) {
		if (!seconds || seconds < 0) {
			return "";
		}
		const hours = Math.floor(seconds / 3600);
		const minutes = Math.floor((seconds % 3600) / 60);
		if (hours >= 24) {
			const days = Math.floor(hours / 24);
			return __("{0} d", [days]);
		}
		if (hours > 0) {
			return __("{0} h {1} m", [hours, minutes]);
		}
		return __("{0} m", [minutes]);
	}

	render_bed_card(bed) {
		const readiness =
			bed.display_readiness || bed.operational_readiness || "Vacant";
		const readiness_label = readiness === "Occupied" ? __("Occupied") : readiness;
		const indicator = this.readiness_indicator(readiness);
		const border_class = this.card_border_class(bed);
		const occ = bed.occupancy;
		let patient_html = `<div class="bed-board-card__patient bed-board-card__patient--vacant">${__(
			"No patient",
		)}</div>`;

		if (occ && occ.phi_visible && occ.inpatient_record) {
			const elapsed = this.format_elapsed(occ.elapsed_seconds);
			const elapsed_html = elapsed
				? `<span class="bed-board-card__elapsed text-muted small">${__(
						"In bed {0}",
						[elapsed],
				  )}</span>`
				: "";
			const scheduled = occ.discharge_scheduled
				? `<span class="indicator-pill orange filterable no-indicator-dot bed-board-card__tag">${__(
						"Discharge scheduled",
				  )}</span>`
				: "";
			patient_html = `
					<div class="bed-board-card__patient">
						<a class="bold" href="/app/inpatient-record/${encodeURIComponent(
							occ.inpatient_record,
						)}">
							${frappe.utils.escape_html(occ.patient_name || occ.patient)}
						</a>
						${scheduled}
						${elapsed_html}
					</div>`;
		} else if (occ && occ.occupied) {
			patient_html = `<div class="bed-board-card__patient text-muted">${__(
				"Occupied",
			)}</div>`;
		} else if (
			bed.reservation &&
			bed.reservation.phi_visible &&
			bed.reservation.patient
		) {
			const expected = bed.reservation.expected_admission
				? frappe.datetime.str_to_user(bed.reservation.expected_admission)
				: "";
			const expected_html = expected
				? `<span class="bed-board-card__elapsed text-muted small">${__(
						"Expected admission {0}",
						[expected],
				  )}</span>`
				: "";
			const reservation_link = bed.reservation.bed_reservation
				? `<a class="text-muted small" href="/app/bed-reservation/${encodeURIComponent(
						bed.reservation.bed_reservation,
				  )}">${__("Reservation")}</a>`
				: "";
			patient_html = `
					<div class="bed-board-card__patient">
						<span class="text-muted small">${__("Reserved for")}</span>
						<span class="bold">${frappe.utils.escape_html(
							bed.reservation.patient_name || bed.reservation.patient,
						)}</span>
						${expected_html}
						${reservation_link}
					</div>`;
		} else if (bed.reservation) {
			patient_html = `<div class="bed-board-card__patient text-muted">${__(
				"Reserved",
			)}</div>`;
		}

		const show_physical_note =
			bed.occupancy_status === "Occupied" && readiness !== "Occupied";
		const physical_badge = show_physical_note
			? `<span class="indicator-pill ${PHYSICAL_OCCUPIED_INDICATOR} filterable no-indicator-dot bed-board-card__tag">${__(
					"Physical: Occupied",
			  )}</span>`
			: "";

		const block_html = bed.block_reason
			? `<div class="bed-board-card__note text-muted small">${frappe.utils.escape_html(
					bed.block_reason,
			  )}</div>`
			: "";

		const attrs_html =
			healthcare.bed_allocation_picker?.render_attribute_pills(bed) || "";
		const attrs_section = attrs_html
			? `<div class="bed-board-card__attrs">${attrs_html}</div>`
			: "";

		const selected =
			this.selected_bed && this.selected_bed.service_unit === bed.service_unit
				? " bed-board-card--selected"
				: "";

		return `
				<article class="bed-board-card bed-board-card--selectable bed-board-card--${border_class}${selected}"
					data-service-unit="${frappe.utils.escape_html(bed.service_unit)}"
					tabindex="0"
					role="button">
					<header class="bed-board-card__header">
						<a class="bed-board-card__title" href="/app/healthcare-service-unit/${encodeURIComponent(
							bed.service_unit,
						)}">
							${frappe.utils.escape_html(bed.label)}
						</a>
						<span class="indicator-pill ${indicator} filterable no-indicator-dot ellipsis">
							${frappe.utils.escape_html(readiness_label)}
						</span>
					</header>
					${patient_html}
					${physical_badge}
					${attrs_section}
					${block_html}
				</article>
			`;
	}

	sync_selected_bed(beds) {
		if (!this.selected_bed) {
			this.render_action_bar(null);
			return;
		}
		const match = beds.find(b => b.service_unit === this.selected_bed.service_unit);
		if (match) {
			this.selected_bed = match;
			this.render_action_bar(match);
		} else {
			this.selected_bed = null;
			this.render_action_bar(null);
		}
	}

	select_bed(bed) {
		this.selected_bed = bed;
		this.main_section
			.find(".bed-board-card")
			.removeClass("bed-board-card--selected");
		if (bed) {
			this.main_section
				.find(`[data-service-unit="${CSS.escape(bed.service_unit)}"]`)
				.addClass("bed-board-card--selected");
		}
		this.render_action_bar(bed);
	}

	render_action_bar(bed) {
		const bar = this.main_section.find('[data-field="actions"]');
		if (!bed) {
			bar.addClass("hidden").empty();
			return;
		}
		const toolbar = bed.toolbar || {};
		const buttons = [];
		if (toolbar.start_maintenance) {
			buttons.push(
				`<button type="button" class="btn btn-default btn-sm" data-board-action="maintenance">${__(
					"Start Maintenance",
				)}</button>`,
			);
		}
		if (toolbar.block_bed) {
			buttons.push(
				`<button type="button" class="btn btn-default btn-sm" data-board-action="block">${__(
					"Block Bed",
				)}</button>`,
			);
		}
		if (toolbar.unblock_bed) {
			buttons.push(
				`<button type="button" class="btn btn-default btn-sm" data-board-action="unblock">${__(
					"Unblock Bed",
				)}</button>`,
			);
		}
		if (this.board_meta.bed_reservation_enabled) {
			buttons.push(
				`<button type="button" class="btn btn-default btn-sm" data-board-action="reserve">${__(
					"Reserve Bed",
				)}</button>`,
			);
		}
		if (bed.may_manage_bed_metadata) {
			buttons.push(
				`<button type="button" class="btn btn-default btn-sm" data-board-action="attributes">${__(
					"Edit Attributes",
				)}</button>`,
			);
		}
		buttons.push(
			`<button type="button" class="btn btn-default btn-sm" data-board-action="open">${__(
				"Open Bed Record",
			)}</button>`,
		);

		bar.removeClass("hidden").html(`
			<span class="bed-board-actions__label">${__("Selected: {0}", [
				frappe.utils.escape_html(bed.label),
			])}</span>
			<div class="bed-board-actions__buttons">${buttons.join("")}</div>
		`);

		bar.off("click").on("click", "[data-board-action]", event => {
			const action = event.currentTarget.getAttribute("data-board-action");
			const on_done = () => this.load_board();
			if (action === "block") {
				healthcare.bed_board_actions.prompt_block(bed.service_unit, on_done);
			} else if (action === "unblock") {
				healthcare.bed_board_actions.prompt_unblock(bed.service_unit, on_done);
			} else if (action === "maintenance") {
				healthcare.bed_board_actions.prompt_maintenance(
					bed.service_unit,
					on_done,
				);
			} else if (action === "reserve") {
				healthcare.bed_board_actions.open_reservation_form(bed.service_unit);
			} else if (action === "attributes") {
				healthcare.bed_board_actions.prompt_edit_attributes(bed, on_done);
			} else if (action === "open") {
				frappe.set_route("Form", "Healthcare Service Unit", bed.service_unit);
			}
		});
	}

	bind_bed_card_events(grid) {
		const board = this;
		const select_from_card = (card, event) => {
			if ($(event.target).closest("a").length) {
				return;
			}
			const su = card.getAttribute("data-service-unit");
			if (!su) {
				return;
			}
			const bed = board._beds_by_unit?.[su];
			if (bed) {
				board.select_bed(bed);
			}
		};
		grid.find(".bed-board-card").on("click", function (event) {
			select_from_card(this, event);
		});
		grid.find(".bed-board-card").on("keydown", function (event) {
			if ($(event.target).closest("a").length) {
				return;
			}
			if (event.key !== "Enter" && event.key !== " ") {
				return;
			}
			event.preventDefault();
			select_from_card(this, event);
		});
	}

	render_grid(beds) {
		const grid = this.main_section.find('[data-field="grid"]');
		grid.empty().removeClass("bed-board-grid--loading");
		this._beds_by_unit = {};
		beds.forEach(bed => {
			this._beds_by_unit[bed.service_unit] = bed;
		});

		if (!beds.length) {
			const message = this.is_all_wards_view()
				? __("No inpatient beds are available for your account.")
				: __("No inpatient beds in this ward.");
			grid.append(`<div class="bed-board-empty text-muted">${message}</div>`);
			return;
		}

		if (this.is_all_wards_view()) {
			const by_ward = new Map();
			beds.forEach(bed => {
				const key = bed.ward_label || bed.ward || "";
				if (!by_ward.has(key)) {
					by_ward.set(key, []);
				}
				by_ward.get(key).push(bed);
			});
			by_ward.forEach((ward_beds, ward_label) => {
				grid.append(
					`<h4 class="bed-board-ward-heading">${frappe.utils.escape_html(
						ward_label,
					)}</h4>`,
				);
				ward_beds.forEach(bed => grid.append(this.render_bed_card(bed)));
			});
			this.bind_bed_card_events(grid);
			return;
		}

		beds.forEach(bed => grid.append(this.render_bed_card(bed)));
		this.bind_bed_card_events(grid);
	}
}
