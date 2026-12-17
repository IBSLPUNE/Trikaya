
import re
import frappe
from frappe import _
from frappe.utils import now

LOG = frappe.logger("so_amend", allow_site=True, file_count=5)


# ============================================
# Helpers
# ============================================

def _has_field(doc, fieldname):
    return doc.meta.has_field(fieldname)


def _next_from_base(base: str) -> str:
    """
    Returns the next available name.
    SO-0001 -> SO-0001-1 -> SO-0001-2
    """
    n = 1

    while True:
        name = f"{base}-{n}"

        if not frappe.db.exists("Sales Order", name):
            return name

        n += 1


# def _base_for_new_clone(src):
#     """
#     Compute original base from name.
#     SO-0001     -> SO-0001
#     SO-0001-1   -> SO-0001
#     SO-0001-2   -> SO-0001
#     """
#     name = src.name or ""

#     m = re.match(r"^(.*)-(\d+)$", name)

#     if m:
#         return m.group(1)

#     return name



def _base_for_new_clone(src):
    """
    Find original SO name using previous SO chain.
    SO-0001     -> SO-0001
    SO-0001-1   -> SO-0001
    SO-0001-2   -> SO-0001
    """

    current_name = src.name

    # Prefer previous SO reference
    if _has_field(src, "custom_previous_sales_order"):

        previous = src.custom_previous_sales_order
        visited = set()

        while previous and previous not in visited:

            visited.add(previous)

            if not frappe.db.exists("Sales Order", previous):
                break

            previous_doc = frappe.get_doc(
                "Sales Order",
                previous
            )

            current_name = previous

            previous = (
                previous_doc.custom_previous_sales_order
                if _has_field(
                    previous_doc,
                    "custom_previous_sales_order"
                )
                else None
            )

        return current_name

    # Fallback for older amendment records
    match = re.match(r"^(.*)-(\d+)$", src.name or "")

    if match and frappe.db.exists("Sales Order", match.group(1)):
        return match.group(1)

    return src.name



def _close_original(src_name: str):
    """
    Close original Sales Order.
    """

    values = {
        "status": "Closed",
        "modified": now()
    }

    meta = frappe.get_meta("Sales Order")

    if meta.has_field("workflow_state"):
        values["workflow_state"] = "Closed"

    frappe.db.set_value(
        "Sales Order",
        src_name,
        values,
        update_modified=False
    )

    LOG.info(f"[CLOSED] {src_name}")


def _safe_zero(doc, fields):
    for fieldname in fields:
        if _has_field(doc, fieldname):
            try:
                setattr(doc, fieldname, 0)
            except Exception:
                pass


def _safe_clear(doc, fields):
    for fieldname in fields:
        if _has_field(doc, fieldname):
            try:
                setattr(doc, fieldname, None)
            except Exception:
                pass


def _defensive_clear_fields(doc, substrings):
    """
    Clear fields containing specified reference keywords.
    """

    for key in doc.as_dict():

        if any(s in key.lower() for s in substrings):

            if _has_field(doc, key):
                try:
                    setattr(doc, key, None)
                except Exception:
                    pass


# ============================================
# Clone cleaner
# ============================================

def _prep_clone(src, base):
    """
    Prepare cloned Sales Order.

    - Reset delivery and billing progress.
    - Remove transaction references.
    - Reset workflow.
    - Store immediate previous SO.
    """

    clone = frappe.copy_doc(src)

    clone.docstatus = 0

    # ------------------------------
    # Header resets
    # ------------------------------

    _safe_zero(clone, [
        "per_delivered",
        "per_billed",
        "per_picked",
        "per_packed",
        "per_installed",
        "per_returned",
        "per_produced"
    ])

    _safe_clear(clone, [
        "workflow_state",
        "status"
    ])

    if _has_field(clone, "workflow_state"):
        clone.workflow_state = "Draft"

    # ------------------------------
    # Previous Sales Order reference
    # ------------------------------

    if _has_field(clone, "custom_previous_sales_order"):
        clone.custom_previous_sales_order = src.name

    # ------------------------------
    # Item resets
    # ------------------------------

    item_zero_fields = [
        "delivered_qty",
        "billed_qty",
        "billed_amt",
        "returned_qty",
        "picked_qty",
        "packed_qty",
        "produced_qty",
        "work_order_qty"
    ]

    item_clear_fields = [
        "delivery_note",
        "dn_detail",
        "sales_invoice",
        "si_detail",
        "prevdoc_docname",
        "prevdoc_detail_docname",
        "prevdoc_doctype",
        "pick_list",
        "pick_list_item",
        "work_order",
        "work_order_item",
        "production_plan",
        "production_plan_item"
    ]

    defensive_item_fields = [
        "delivery_note",
        "sales_invoice",
        "pick_list",
        "work_order",
        "prevdoc"
    ]

    for item in clone.items:

        _safe_zero(item, item_zero_fields)

        _safe_clear(item, item_clear_fields)

        _defensive_clear_fields(
            item,
            defensive_item_fields
        )

    # ------------------------------
    # Packed Items
    # ------------------------------
    # Preserve packed item rows from the original.
    # Their quantities and linkage should be reviewed
    # if the SO uses packing functionality.

    # ------------------------------
    # Return prepared clone
    # ------------------------------

    return clone


# ============================================
# Renamer
# ============================================

def _force_rename_so(old_name: str, base: str) -> str:

    n = 1

    while True:

        target = f"{base}-{n}"

        if not frappe.db.exists("Sales Order", target):
            break

        n += 1

    if target != old_name:

        frappe.rename_doc(
            "Sales Order",
            old_name,
            target,
            force=True,
            merge=False
        )

    return target


# ============================================
# Chain / latest logic
# ============================================

def _parse_index(name: str, base: str) -> int:

    if name == base:
        return 0

    prefix = base + "-"

    if name.startswith(prefix):

        tail = name[len(prefix):]

        try:
            return int(tail)
        except Exception:
            return 0

    return 0


def _is_latest_in_chain(so):

    base = _base_for_new_clone(so)

    child_names = frappe.db.get_all(
        "Sales Order",
        filters=[
            ["Sales Order", "name", "like", f"{base}-%"]
        ],
        pluck="name"
    )

    names = [base] + child_names

    latest = max(
        names,
        key=lambda nm: _parse_index(nm, base)
    )

    return latest == so.name


def _can_amend_so_internal(so):

    if so.docstatus != 1:
        return False

    # Closed SO cannot be amended again
    if (so.status or "").lower() == "closed":
        return False

    if (
        _has_field(so, "workflow_state")
        and (so.workflow_state or "").lower() == "closed"
    ):
        return False

    if not _is_latest_in_chain(so):
        return False

    return True


# ============================================
# REGULAR AMEND
# ============================================

def _amend_regular(src):

    base = _base_for_new_clone(src)

    LOG.info(f"[REGULAR] base={base}")

    clone = _prep_clone(src, base)

    # Generate desired name
    desired = _next_from_base(base)

    clone.name = desired
    clone.flags.name_set = True

    for fieldname in ("naming_series", "series_value"):

        if _has_field(clone, fieldname):
            setattr(clone, fieldname, None)

    # Close original
    _close_original(src.name)

    # Insert new draft
    clone.insert(ignore_permissions=True)

    # Safety rename
    if clone.name != desired:

        frappe.rename_doc(
            "Sales Order",
            clone.name,
            desired,
            force=True,
            merge=False
        )

    LOG.info(f"[DONE] New draft {desired}")

    return desired


# ============================================
# PUBLIC: can_amend_so
# ============================================

@frappe.whitelist()
def can_amend_so(so_name: str):

    so = frappe.get_doc("Sales Order", so_name)

    return _can_amend_so_internal(so)


# ============================================
# SMART PUBLIC API
# ============================================

@frappe.whitelist()
def amend_so_smart(so_name: str):

    src = frappe.get_doc("Sales Order", so_name)

    # 1) Validate amendment eligibility
    if not _can_amend_so_internal(src):

        frappe.throw(
            _("Amend is not allowed on this Sales Order.")
        )

    # 2) Defensive draft check
    if src.docstatus == 0:

        frappe.throw(
            _("Amend is not allowed on Draft.")
        )

    # 3) Create amended copy
    new_name = _amend_regular(src)

    LOG.info(
        f"[DONE] Original SO: {src.name}, New SO: {new_name}"
    )

    return new_name
