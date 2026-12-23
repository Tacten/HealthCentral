frappe.provide("healthcare.bed_allocation_picker");

const PICKER_READINESS_COLORS = {
	Vacant: "green",
	"Ready for allocation": "blue",
	Occupied: "cyan",
	Reserved: "orange",
	Cleaning: "yellow",
	Maintenance: "red",
	Blocked: "red",
	"Held for return": "purple",
};

healthcare.bed_allocation_picker.READINESS_COLORS = PICKER_READINESS_COLORS;

healthcare.bed_allocation_picker.render_attribute_pills = function (bed) {
	const pills = [];
	const category = bed.bed_category;
	if (category && category !== "General") {
		pills.push({ label: category, css: "bed-attr-pill--category" });
	}
	const isolation = bed.isolation_level;
	if (isolation && isolation !== "None") {
		pills.push({ label: isolation, css: "bed-attr-pill--isolation" });
	}
	const gender = bed.gender_suitability;
	if (gender && gender !== "Any") {
		pills.push({ label: gender, css: "bed-attr-pill--gender" });
	}
	if (bed.oxygen_available) {
		pills.push({ label: __("O₂"), css: "bed-attr-pill--equipment" });
	}
	if (bed.ventilator_available) {
		pills.push({ label: __("Vent"), css: "bed-attr-pill--equipment" });
	}
	if (!pills.length) {
		return "";
	}
	return pills
		.map(
			pill =>
				`<span class="bed-attr-pill ${pill.css}">${frappe.utils.escape_html(
					pill.label,
				)}</span>`,
		)
		.join("");
};

healthcare.bed_allocation_picker.indicator_for = function (display_readiness) {
	return PICKER_READINESS_COLORS[display_readiness] || "gray";
};

class BedAllocationPicker {
	constructor({
		parent,
		patient,
		company,
		service_unit_type,
		on_change,
		allocatable_only = true,
	}) {
		this.$parent = $(parent);
		this.patient = patient;
		this.company = company;
		this.service_unit_type = service_unit_type || null;
		this.on_change = on_change;
		this.allocatable_only = allocatable_only;
		this.selected_service_unit = null;
		this._request_id = 0;
		this.$parent.addClass("bed-allocation-picker-host");
		this.$parent.html(
			`<div class="bed-allocation-picker">
				<div class="bed-allocation-picker__meta text-muted small"></div>
				<div class="bed-allocation-picker__grid"></div>
				<div class="bed-allocation-picker__empty text-muted small hidden"></div>
			</div>`,
		);
		this.$meta = this.$parent.find(".bed-allocation-picker__meta");
		this.$grid = this.$parent.find(".bed-allocation-picker__grid");
		this.$empty = this.$parent.find(".bed-allocation-picker__empty");
	}

	set_service_unit_type(service_unit_type) {
		this.service_unit_type = service_unit_type || null;
		this.selected_service_unit = null;
		if (this.on_change) {
			this.on_change(null);
		}
		this.refresh();
	}

	get_value() {
		return this.selected_service_unit;
	}

	set_value(service_unit) {
		this.selected_service_unit = service_unit || null;
		this.$grid.find(".bed-picker-tile").removeClass("bed-picker-tile--selected");
		if (service_unit) {
			this.$grid
				.find(`[data-service-unit="${CSS.escape(service_unit)}"]`)
				.addClass("bed-picker-tile--selected");
		}
	}

	refresh() {
		if (!this.patient || !this.company) {
			return;
		}
		const request_id = ++this._request_id;
		this.$grid.addClass("bed-allocation-picker__grid--loading");
		frappe
			.xcall("healthcare.healthcare.api.bed_picker.get_bed_allocation_picker", {
				patient: this.patient,
				company: this.company,
				service_unit_type: this.service_unit_type,
			})
			.then(data => {
				if (request_id !== this._request_id) {
					return;
				}
				this.render(data);
			})
			.finally(() => {
				this.$grid.removeClass("bed-allocation-picker__grid--loading");
			});
	}

	render(data) {
		const beds = (data.beds || []).filter(bed =>
			this.allocatable_only ? bed.allocatable : true,
		);
		const total = data.total || 0;
		const alloc = data.allocatable_count || 0;
		const type_label = this.service_unit_type || __("All bed types");
		this.$meta.text(__("{0} — {1}/{2} allocatable", [type_label, alloc, total]));

		if (!beds.length) {
			this.$grid.empty();
			this.$empty
				.removeClass("hidden")
				.text(__("No allocatable beds match this filter."));
			return;
		}
		this.$empty.addClass("hidden");

		const html = beds.map(bed => this.render_tile(bed)).join("");
		this.$grid.html(html);

		this.$grid.find(".bed-picker-tile").on("click", event => {
			const tile = event.currentTarget;
			const su = tile.getAttribute("data-service-unit");
			if (!su || tile.classList.contains("bed-picker-tile--disabled")) {
				return;
			}
			this.selected_service_unit = su;
			this.$grid
				.find(".bed-picker-tile")
				.removeClass("bed-picker-tile--selected");
			$(tile).addClass("bed-picker-tile--selected");
			this.on_change?.(su);
		});

		if (
			this.selected_service_unit &&
			beds.some(b => b.service_unit === this.selected_service_unit)
		) {
			this.set_value(this.selected_service_unit);
		}
	}

	render_tile(bed) {
		const readiness =
			bed.display_readiness || bed.operational_readiness || "Vacant";
		const color = healthcare.bed_allocation_picker.indicator_for(readiness);
		const disabled = !bed.allocatable;
		const pills = healthcare.bed_allocation_picker.render_attribute_pills(bed);
		const icon = frappe.utils.icon("bed", "md");
		return `
			<button type="button"
				class="bed-picker-tile bed-picker-tile--${color}${
					disabled ? " bed-picker-tile--disabled" : ""
				}"
				data-service-unit="${frappe.utils.escape_html(bed.service_unit)}"
				${disabled ? "disabled" : ""}>
				<span class="bed-picker-tile__icon">${icon}</span>
				<span class="bed-picker-tile__title">${frappe.utils.escape_html(bed.label)}</span>
				<span class="indicator-pill ${color} filterable no-indicator-dot ellipsis bed-picker-tile__state">
					${frappe.utils.escape_html(readiness)}
				</span>
				${pills ? `<span class="bed-picker-tile__attrs">${pills}</span>` : ""}
			</button>`;
	}
}

healthcare.bed_allocation_picker.BedAllocationPicker = BedAllocationPicker;
