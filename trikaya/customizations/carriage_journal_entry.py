import frappe
from frappe import _
from frappe.utils import flt

EXPENSE_ACCOUNT = "Carriage Outward"
PAYABLE_ACCOUNT = "Carriage Outward Payable"
AUTO_SUBMIT = True  # set False to leave the Journal Entry in draft for review


def _is_carriage_incoterm(incoterm):
    """True for FOR, and for any Incoterm whose name contains SELF (e.g. Self, SELF FOR)."""
    name = (incoterm or "").strip().upper()
    return name == "FOR" or "SELF" in name


def create_carriage_je_on_submit(doc, method=None):
    """Sales Invoice on_submit: Dr Carriage Outward / Cr Carriage Outward Payable."""
    if not _is_carriage_incoterm(doc.get("incoterm")):
        return
    if doc.get("custom_carriage_journal_entry"):
        return

    rate = flt(doc.get("custom_freight_rate"))
    if rate <= 0:
        return

    amount = flt(rate * flt(doc.total_qty), doc.precision("grand_total"))
    if amount <= 0:
        return

    abbr = frappe.get_cached_value("Company", doc.company, "abbr")
    expense_acc = f"{EXPENSE_ACCOUNT} - {abbr}"
    payable_acc = f"{PAYABLE_ACCOUNT} - {abbr}"

    je = frappe.new_doc("Journal Entry")
    je.voucher_type = "Journal Entry"
    je.company = doc.company
    je.posting_date = doc.posting_date
    je.custom_against_sales_invoice = doc.name
    je.user_remark = _("Carriage outward provision against {0}").format(doc.name)

    je.append("accounts", {
        "account": expense_acc,
        "debit_in_account_currency": amount,
        "cost_center": doc.cost_center,
        "project": doc.project,
    })
    je.append("accounts", {
        "account": payable_acc,
        "credit_in_account_currency": amount,
        "cost_center": doc.cost_center,
        "project": doc.project,
    })

    # system-generated entry: the invoice submitter may not have Journal Entry rights
    je.flags.ignore_permissions = True
    je.insert()
    if AUTO_SUBMIT:
        je.submit()

    doc.db_set("custom_carriage_journal_entry", je.name, update_modified=False)
    doc.custom_carriage_journal_entry = je.name


def cancel_carriage_je(doc, method=None):
    """Sales Invoice before_cancel: cancel the carriage JE and clear the link fields."""
    je = doc.get("custom_carriage_journal_entry")
    if je:
        if frappe.db.get_value("Journal Entry", je, "docstatus") == 1:
            je_doc = frappe.get_doc("Journal Entry", je)
            je_doc.flags.ignore_links = True  # the SI <-> JE link is ours, don't block on it
            je_doc.cancel()  # its on_cancel hook clears both link fields in the database
        # the invoice is saved right after this hook, so clear the in-memory value too
        doc.custom_carriage_journal_entry = None


def unlink_carriage_je(doc, method=None):
    """Journal Entry on_cancel: clear the link on the invoice and on the entry itself."""
    si = doc.get("custom_against_sales_invoice")
    if not si:
        return

    if frappe.db.get_value("Sales Invoice", si, "custom_carriage_journal_entry") == doc.name:
        frappe.db.set_value(
            "Sales Invoice", si, "custom_carriage_journal_entry", None, update_modified=False
        )
    frappe.db.set_value(
        "Journal Entry", doc.name, "custom_against_sales_invoice", None, update_modified=False
    )
