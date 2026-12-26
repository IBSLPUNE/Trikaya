from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def execute():
    create_custom_fields(
        {
            "Sales Invoice": [
                {
                    "fieldname": "custom_carriage_journal_entry",
                    "label": "Carriage Journal Entry",
                    "fieldtype": "Link",
                    "options": "Journal Entry",
                    "read_only": 1,
                    "no_copy": 1,
                    "print_hide": 1,
                    "insert_after": "custom_freight_rate",
                }
            ],
            "Journal Entry": [
                {
                    "fieldname": "custom_against_sales_invoice",
                    "label": "Against Sales Invoice",
                    "fieldtype": "Link",
                    "options": "Sales Invoice",
                    "read_only": 1,
                    "no_copy": 1,
                    "insert_after": "user_remark",
                }
            ],
        }
    )
