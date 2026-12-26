frappe.ui.form.on("Sales Invoice", {
    refresh(frm) {
        if (
            frm.doc.docstatus === 1 &&
            frm.doc.incoterm === "FOR" &&
            flt(frm.doc.custom_freight_rate) > 0 &&
            !frm.doc.custom_carriage_journal_entry
        ) {
            frm.add_custom_button(
                __("Carriage Journal Entry"),
                () => {
                    const amount = flt(frm.doc.custom_freight_rate) * flt(frm.doc.total_qty);
                    frappe.confirm(
                        __("Create carriage Journal Entry for {0}?", [
                            format_currency(amount, frm.doc.currency),
                        ]),
                        () => {
                            frappe.call({
                                method: "trikaya.customizations.carriage_journal_entry.make_carriage_journal_entry",
                                args: { sales_invoice: frm.doc.name },
                                freeze: true,
                                callback(r) {
                                    if (r.message) {
                                        frm.reload_doc();
                                        frappe.set_route("Form", "Journal Entry", r.message);
                                    }
                                },
                            });
                        }
                    );
                },
                __("Create")
            );
        }
    },
});
