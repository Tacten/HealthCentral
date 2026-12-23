frappe.provide("healthcare.bed_type_capacity");

class BedTypeCapacityStrip {
	constructor({ parent, patient, company, selected_type = null, on_select }) {
		this.$parent = $(parent);
		this.patient = patient;
		this.company = company;
		this.selected_type = selected_type || null;
		this.on_select = on_select;
		this._request_id = 0;
		this.$parent.addClass("bed-type-capacity-strip-host");
		this.$parent.html(
			`<div class="bed-type-capacity-strip">
				<div class="bed-type-capacity-strip__hint text-muted small">${__(
					"Open allocatable beds by type (tap to set Service Unit Type)",
				)}</div>
				<div class="bed-type-capacity-strip__chips"></div>
				<div class="bed-type-capacity-strip__empty text-muted small hidden"></div>
			</div>`,
		);
		this.$chips = this.$parent.find(".bed-type-capacity-strip__chips");
		this.$empty = this.$parent.find(".bed-type-capacity-strip__empty");
	}

	set_selected(service_unit_type) {
		this.selected_type = service_unit_type || null;
		this.$chips
			.find(".bed-type-capacity-chip")
			.removeClass("bed-type-capacity-chip--selected");
		if (this.selected_type) {
			this.$chips
				.find(".bed-type-capacity-chip")
				.filter(
					(_, el) =>
						$(el).attr("data-service-unit-type") === this.selected_type,
				)
				.addClass("bed-type-capacity-chip--selected");
		}
	}

	refresh() {
		if (!this.patient || !this.company) {
			this.$chips.empty();
			this.$empty
				.removeClass("hidden")
				.text(__("Patient and company are required."));
			return;
		}

		const request_id = ++this._request_id;
		this.$chips.addClass("bed-type-capacity-strip__chips--loading");

		frappe
			.xcall(
				"healthcare.healthcare.api.bed_picker.get_service_unit_type_capacity",
				{
					patient: this.patient,
					company: this.company,
				},
			)
			.then(rows => {
				if (request_id !== this._request_id) {
					return;
				}
				this.$chips.removeClass("bed-type-capacity-strip__chips--loading");
				this.render(rows || []);
			});
	}

	render(rows) {
		this.$chips.empty();
		if (!rows.length) {
			this.$empty
				.removeClass("hidden")
				.text(__("No inpatient bed types found for this company."));
			return;
		}
		this.$empty.addClass("hidden");

		rows.forEach(row => {
			const type = row.service_unit_type;
			const label = row.label || type;
			const alloc = row.allocatable_count ?? 0;
			const total = row.total ?? 0;
			const full = alloc <= 0;
			const $chip = $(`
				<button type="button" class="btn btn-default btn-sm bed-type-capacity-chip"
					data-service-unit-type="${frappe.utils.escape_html(type)}">
					<span class="bed-type-capacity-chip__label">${frappe.utils.escape_html(label)}</span>
					<span class="bed-type-capacity-chip__count">${alloc}/${total}</span>
				</button>
			`);
			if (full) {
				$chip.addClass("bed-type-capacity-chip--full");
			}
			if (this.selected_type === type) {
				$chip.addClass("bed-type-capacity-chip--selected");
			}
			$chip.on("click", () => {
				if (this.on_select) {
					this.on_select(type);
				}
				this.set_selected(type);
			});
			this.$chips.append($chip);
		});
	}
}

healthcare.bed_type_capacity.BedTypeCapacityStrip = BedTypeCapacityStrip;
