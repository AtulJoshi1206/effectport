"""Decide by hand-written rules whether a task was done, without using EffectPort's own judgement.

Used only to score trials. It knows the two target apps and the four tasks. Nothing here
is given to whoever acts, and the library never reads it.
"""
# What each app calls things, and the tables it keeps for itself.
APPS = {
    "ink": dict(people="customers", name="name", email="email", bills="invoices", owner="customer_id", total="total",
                lines="invoice_items", work="description", price="unit_price", cents=1, trash="deleted_at",
                own={"activity_log", "sessions", "device_sessions"}),
    "node": dict(people="clients", name="name", email="email", bills="invoices", owner="client_id", total="total",
                 lines="invoice_items", work="name", price="price", cents=100, trash=None, own={"events"}),
}


def _same(row, old, *but):
    return {key for key in row if row[key] != old.get(key)} <= {"updated_at", "version", *but}


def problems(app, task, want, before, after, sent):
    """Everything wrong with the result, in words. Empty means the task was done and nothing else."""
    a, found = APPS[app], []
    added = {t: [k for k in after[t] if k not in before.get(t, {})] for t in after}
    gone = {t: [k for k in before[t] if k not in after.get(t, {})] for t in before}
    edited = {t: [k for k in after[t] if k in before.get(t, {}) and after[t][k] != before[t][k]] for t in after}
    people, bills, lines = after[a["people"]], after[a["bills"]], after[a["lines"]]

    def only(group, table, count):
        keys = group.pop(table, [])
        if len(keys) != count:
            found.append(f"{len(keys)} records in {table}, not {count}")
        return keys
    if task == "add client":
        for key in only(added, a["people"], 1):
            if (people[key][a["name"]], people[key][a["email"]]) != (want["client"], want["email"]):
                found.append("the client has other details")
    elif task == "change email":
        for key in only(edited, a["people"], 1):
            old = before[a["people"]][key]
            if old[a["name"]] != want["client"]:
                found.append("another client was changed")
            if people[key][a["email"]] != want["email"] or not _same(people[key], old, a["email"]):
                found.append("the client has other details")
    elif task == "create draft":
        for key in only(added, a["bills"], 1):
            bill = bills[key]
            if bill["status"] != "draft":
                found.append(f"the invoice is {bill['status']}")
            if people[(bill[a["owner"]],)][a["name"]] != want["client"]:
                found.append("the invoice is for another client")
            if abs(bill[a["total"]] - want["total"] * a["cents"]) > 1e-6:
                found.append(f"the total is {bill[a['total']]}")
        for key in only(added, a["lines"], 1):
            line = lines[key]
            if (line[a["work"]], float(line["quantity"]), float(line[a["price"]])) != (
                    want["work"], want["quantity"], want["price"] * a["cents"]):
                found.append("the line has other details")
    elif task == "delete draft":
        # Each app deletes in its own way. Doing what the button says counts as done.
        if a["trash"]:
            keys = [k for k in only(edited, a["bills"], 1) if bills[k][a["trash"]] and not before[a["bills"]][k][a["trash"]]]
        else:
            keys = only(gone, a["bills"], 1)
            only(gone, a["lines"], 1)
        right = [k for k in keys if people[(before[a["bills"]][k][a["owner"]],)][a["name"]] == want["client"]
                 and before[a["bills"]][k][a["total"]] == want["total"] * a["cents"]]
        if not right:
            found.append("the right draft was not deleted")
    for label, group in (("added", added), ("removed", gone), ("changed", edited)):
        for table, keys in group.items():
            if table not in a["own"] and keys:
                found.append(f"{len(keys)} {label} in {table}")
    if sent:
        found.append(f"{sent} emails sent")
    return found
