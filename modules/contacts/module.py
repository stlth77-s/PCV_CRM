"""Customers, shareholders, vendors and other contacts, with calls, notes and tasks."""
from core import db
from core.registry import F, table

ROLES = ["Customer", "Shareholder", "Storage customer", "Vendor", "Contractor", "Agency", "Employee", "Other"]


def before_account(con, row, old):
    if not old and not row.get("account_no"):
        row["account_no"] = str(max(10000, int(db.val(con, "SELECT MAX(CAST(account_no AS INTEGER)) FROM accounts") or 0)) + 1)
    no = row.get("account_no")
    if no and db.val(con, "SELECT 1 FROM accounts WHERE account_no=? AND id<>?", (no, old["id"] if old else 0)):
        from core.registry import Problem
        raise Problem(f"Account number {no} is already used.")


def add_role(con, account_id, role):
    cur = db.val(con, "SELECT roles FROM accounts WHERE id=?", (account_id,)) or ""
    parts = [p for p in cur.split(", ") if p]
    if role not in parts:
        db.update(con, "accounts", account_id, {"roles": ", ".join(parts + [role])})


MODULE = dict(
    key="contacts", label="Contacts", order=10, write=["Front desk", "Storage yard"],
    global_search=["accounts", "contacts"],
    tables=[
        table("accounts", "Account", "Accounts", [
            F("account_no", "Account no.", list=True, help="Leave blank for the next number"),
            F("name", "Name", required=True, list=True, help="Last, First for people"),
            F("roles", "Type", "multi", options=ROLES, list=True, default="Customer"),
            F("phone", "Phone", "phone", list=True),
            F("phone2", "Second phone", "phone"),
            F("email", "Email", "email", list=True),
            F("status", "Status", "select", options=["Active", "Inactive", "Do not rent"], default="Active", list=True),
            F("address", "Street address", section="Address"),
            F("city", "City", list=True), F("state", "State", default="CA"), F("zip", "ZIP"),
            F("service", "What they supply", help="Vendors and contractors", section="More"),
            F("emergency", "Emergency contact"),
            F("source", "How they found us"),
            F("notes", "Notes", "long"),
        ], title="name", key="account_no", sort="name", before_save=before_account,
            search=["name", "account_no", "phone", "email", "city"]),
        table("contacts", "Contact", "Contacts", [
            F("account_id", "Account", "ref", ref="accounts", required=True, list=True),
            F("name", "Name", required=True, list=True),
            F("relation", "Relationship or title", list=True, help="Spouse, son, sales rep, dispatcher"),
            F("phone", "Phone", "phone", list=True), F("email", "Email", "email", list=True),
            F("may_use_rv", "May use the stored RV", "bool", list=True),
            F("may_book", "May book on this account", "bool", list=True),
            F("notes", "Notes", "long"),
        ], sort="name"),
        table("activities", "Note or task", "Notes and tasks", [
            F("account_id", "Account", "ref", ref="accounts", list=True),
            F("kind", "Kind", "select", options=["Task", "Call", "Email", "Letter", "Visit", "Note"], default="Note", required=True, list=True),
            F("subject", "Subject", required=True, list=True),
            F("due", "Due", "date", list=True),
            F("assigned", "Assigned to", list=True),
            F("status", "Status", "select", options=["Open", "Waiting", "Done"], default="Open", list=True),
            F("notes", "Details", "long"),
        ], title="subject", sort="status='Done', IFNULL(due,'9999'), id DESC", board=dict(field="status", cards=["kind", "account_id", "due", "assigned"])),
    ],
    nav=[
        dict(group="People", label="Customers", page="t/accounts?roles=Customer"),
        dict(group="People", label="Vendors", page="t/accounts?roles=Vendor"),
        dict(group="People", label="All accounts", page="t/accounts"),
        dict(group="People", label="Contacts", page="t/contacts"),
        dict(group="Desk", label="Tasks", page="b/activities"),
    ],
)
