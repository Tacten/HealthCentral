from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def execute():
	create_custom_fields(
		{
			"Sales Invoice Item": [
				{
					"fieldname": "inpatient_billing_cutoff",
					"label": "Inpatient Billing Cutoff",
					"fieldtype": "Datetime",
					"insert_after": "reference_dn",
					"read_only": 1,
				},
			],
		}
	)
