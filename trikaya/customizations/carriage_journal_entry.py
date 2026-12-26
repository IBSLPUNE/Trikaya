import frappe
import frappe
from frappe import _

EXPENSE_ACCOUNT = "Carriage Outward"
PAYABLE_ACCOUNT = "Carriage Outward Payable"
AUTO_SUBMIT = True  # set False to leave the Journal Entry in draft for review


@frappe.whitelist()
def make_carriage_journal_entry(sales_invoice):
    """Dr Carriage Outward Expense / Cr Carriage Outward Payable for FOR sales."""
    si = frappe.get_doc("Sales Invoice", sales_invoice)
    frappe.has_permission("Journal Entry", "create", throw=True)

    if si.docstatus != 1:
        frappe.throw(_("Sales Invoice must be submitted."))
    if si.incoterm != "FOR":
        frappe.throw(_("Carriage entry applies only to FOR sales."))
    if si.custom_carriage_journal_entry:
        frappe.throw(
            _("Journal Entry {0} already exists.").format(si.custom_carriage_journal_entry)
        )

    rate = frappe.utils.flt(si.custom_freight_rate)
    if rate <= 0:
        frappe.throw(_("Freight rate must be greater than zero."))

    amount = frappe.utils.flt(rate * frappe.utils.flt(si.total_qty), si.precision("grand_total"))
    if amount <= 0:
        frappe.throw(_("Carriage amount calculated as zero."))

    abbr = frappe.get_cached_value("Company", si.company, "abbr")
    expense_acc = f"{EXPENSE_ACCOUNT} - {abbr}"
    payable_acc = f"{PAYABLE_ACCOUNT} - {abbr}"

    je = frappe.new_doc("Journal Entry")
    je.voucher_type = "Journal Entry"
    je.company = si.company
    je.posting_date = si.posting_date
    je.custom_against_sales_invoice = si.name
    je.user_remark = _("Carriage outward provision against {0}").format(si.name)

    je.append("accounts", {
        "account": expense_acc,
        "debit_in_account_currency": amount,
        "cost_center": si.cost_center,
        "project": si.project,
    })
    je.append("accounts", {
        "account": payable_acc,
        "credit_in_account_currency": amount,
        "cost_center": si.cost_center,
        "project": si.project,
    })

    je.insert()
    if AUTO_SUBMIT:
        je.submit()

    si.db_set("custom_carriage_journal_entry", je.name, update_modified=False)
    return je.name


def check_carriage_je(doc, method=None):
    """Sales Invoice before_cancel: block while the carriage JE is submitted."""
    je = doc.get("custom_carriage_journal_entry")
    if je and frappe.db.get_value("Journal Entry", je, "docstatus") == 1:
        frappe.throw(_("Cancel Journal Entry {0} first.").format(je))
