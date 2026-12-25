"""Sites, rates, reservations, payments and the site chart."""
import re
from datetime import date, timedelta

from flask import g, jsonify, request

from core import db
from core.auth import is_manager, need_write, staff_only
from core.registry import F, Problem, table
from . import rules
from .site_sizes import SIZES


def decorate(con, rs):
    paid = dict(con.execute("""SELECT reservation_id, SUM(CASE WHEN kind='Refund' THEN -amount ELSE amount END) FROM payments
                               WHERE reservation_id IS NOT NULL GROUP BY reservation_id""").fetchall())
    for r in rs:
        r["paid"] = round(paid.get(r["id"], 0), 2)
        r["balance"] = round((r["total"] or 0) - r["paid"], 2)


def before_payment(con, row, old):
    if old:
        raise Problem("Payments can't be edited. Enter a refund or a new payment to correct one.")
    if re.search(r"\d{13,}", re.sub(r"[ -]", "", (row.get("ref") or "") + " " + (row.get("notes") or ""))):
        raise Problem("That looks like a card number. Never store card numbers here; use the last four digits.")
    if not row.get("amount") or row["amount"] <= 0:
        raise Problem("Enter an amount above zero.")
    if not row.get("reservation_id") and not row.get("trailer_id"):
        raise Problem("Pick the reservation or the stored RV this payment is for.")
    row.setdefault("date", None)
    row["date"] = row["date"] or db.today().isoformat()
    src = "reservations" if row.get("reservation_id") else "trailers"
    row["account_id"] = db.val(con, f"SELECT account_id FROM {src} WHERE id=?", (row.get("reservation_id") or row["trailer_id"],))


def after_payment(con, row, old, user):
    if row["reservation_id"]:
        r = db.one(con, "SELECT * FROM reservations WHERE id=?", (row["reservation_id"],))
        if r["status"] == "Pending" and rules.money(con, r)[1] <= 0:
            db.update(con, "reservations", r["id"], {"status": "Confirmed", "hold_until": None})
            db.log(con, user, "confirmed by payment", "reservations", r["id"])
    if row["trailer_id"] and row["paid_through"] and row["kind"] == "Payment":
        db.update(con, "trailers", row["trailer_id"], {"paid_through": row["paid_through"]})


def register(bp):
    @bp.post("/api/quote")
    @staff_only
    def quote():
        j = request.json
        with db.read() as con:
            rv = db.one(con, "SELECT length, kind, slides FROM trailers WHERE id=?", (j.get("trailer_id"),)) if j.get("trailer_id") else None
            rv = rv or dict(length=0, kind=None, slides=None)
            return jsonify(rules.quote(con, j.get("account_id"), j.get("site_id"), j.get("arrive"), j.get("depart"), bool(j.get("use_free")),
                                       float(j.get("rv_length") or rv["length"] or 0), int(j.get("id") or 0),
                                       rv=dict(kind=rv["kind"] or j.get("rv_kind"), slides=rv["slides"] or j.get("rv_slides"))))

    @bp.get("/api/open-sites")
    @staff_only
    def open_sites():
        a, b = rules.parse(request.args.get("arrive"), request.args.get("depart"))
        ln, rid = request.args.get("length", 0, float), request.args.get("id", 0, int)
        with db.read() as con:
            from modules.grounds.module import screen_sites
            rs = screen_sites(con, free_sites(con, a, b, ln, rid, staff=True), dict(kind=request.args.get("kind"), slides=request.args.get("slides"), length=ln), False)
            return jsonify(rows=[s for s in rs if not s["broken"] or is_manager()])

    @bp.post("/api/reservations")
    @bp.put("/api/reservations/<int:rid>")
    @staff_only
    def save_res(rid=0):
        need_write("reservations")
        j = request.json
        why = (j.get("override") or "").strip()
        if why and not is_manager():
            raise Problem("Only a manager can override a booking rule.", 403)
        with db.write() as con:
            fee = db.setting(con, "change_fee") if rid and j.get("charge_fee") else 0
            rid, q = rules.book(con, j, g.user["username"], rid, override=why, fee=fee)
        return jsonify(id=rid, quote=q)

    @bp.get("/api/reservations/<int:rid>/cancel-terms")
    @staff_only
    def terms(rid):
        with db.read() as con:
            r = db.one(con, "SELECT * FROM reservations WHERE id=?", (rid,))
            if not r:
                raise Problem("That reservation no longer exists.", 404)
            return jsonify(rules.cancel_terms(con, r))

    @bp.post("/api/reservations/<int:rid>/status")
    @staff_only
    def set_status(rid):
        need_write("reservations")
        to = request.json.get("status")
        with db.write() as con:
            r = db.one(con, "SELECT * FROM reservations WHERE id=?", (rid,))
            if not r:
                raise Problem("That reservation no longer exists.", 404)
            if to == "Cancelled":
                return jsonify(rules.cancel(con, r, g.user["username"], request.json.get("note", "")))
            allowed = {"Confirmed": ["Pending", "Checked in"], "Checked in": ["Confirmed"], "Checked out": ["Checked in"]}
            if r["status"] not in allowed.get(to, []):
                raise Problem(f"A {r['status'].lower()} reservation can't be changed to {to}.")
            if to == "Checked in" and r["arrive"] > db.today().isoformat():
                raise Problem("This stay hasn't started yet. Change the arrival date first.")
            if to == "Checked out" and r["depart"] > db.today().isoformat():
                # Leaving early frees the remaining nights for someone else.
                con.execute("DELETE FROM reservation_nights WHERE reservation_id=? AND night>=?", (rid, db.today().isoformat()))
                if db.today().isoformat() > r["arrive"]:
                    db.update(con, "reservations", rid, {"depart": db.today().isoformat()})
            db.update(con, "reservations", rid, {"status": to, "hold_until": None})
            db.log(con, g.user["username"], to.lower(), "reservations", rid)
        return jsonify(ok=True)

    @bp.get("/api/tape")
    @staff_only
    def tape():
        try:
            start = date.fromisoformat(request.args.get("start") or db.today().isoformat())
        except ValueError:
            raise Problem("Pick a start date.")
        days = min(request.args.get("days", 21, int), 45)
        end = start + timedelta(days)
        with db.write() as con:
            rules.expire_holds(con)
        with db.read() as con:
            rs = db.rows(con, """SELECT r.id, r.conf_no, r.site_id, r.arrive, r.depart, r.status, r.use_type, a.name FROM reservations r
                                 JOIN accounts a ON a.id=r.account_id WHERE r.status<>'Cancelled' AND r.arrive<? AND r.depart>?""", (str(end), str(start)))
            return jsonify(start=str(start), days=days, sites=db.rows(con, "SELECT id,number,loop,max_length,longer_ok,status FROM sites ORDER BY CAST(number AS INTEGER), number"),
                           reservations=rs, nights=rules.night_info(con, start, end))


def free_sites(con, a, b, length=0, rid=0, staff=False):
    """Staff also see the 42-ft-or-more sites for longer RVs, since a manager can approve those."""
    return db.rows(con, """SELECT id, number, loop, max_length, longer_ok, amps, rate_add, max_stay FROM sites s WHERE status='Open' AND (max_length IS NULL OR max_length>=? OR (longer_ok=1 AND ?))
        AND (max_stay IS NULL OR max_stay>=?) AND NOT EXISTS (SELECT 1 FROM reservation_nights n WHERE n.site_id=s.id AND n.night>=? AND n.night<? AND n.reservation_id<>?)
        ORDER BY CAST(number AS INTEGER), number""", (length, int(staff), (b - a).days, str(a), str(b), rid))


def load_sizes(con):
    """Once, for a CRM installed before the site map: swap the 45 ft placeholders for the real lengths. Sizes edited by hand stay."""
    if db.val(con, "SELECT value FROM settings WHERE key='site_sizes_loaded'") or not db.val(con, "SELECT 1 FROM sites LIMIT 1"):
        return
    n = 0
    for s in db.rows(con, "SELECT id, number FROM sites WHERE max_length=45 OR max_length IS NULL"):
        ft = SIZES.get(s["number"])
        if ft:
            db.update(con, "sites", s["id"], {"max_length": ft, "longer_ok": int(ft == 42)})
            n += 1
    db.set_setting(con, "site_sizes_loaded", "1")
    db.log(con, None, "loaded site lengths from the map", "sites", None, {"sites": n})


ST = ["Pending", "Confirmed", "Checked in", "Checked out", "Cancelled"]
MODULE = dict(
    key="reservations", label="Reservations", order=40, requires=["contacts", "shareholders", "calendar", "storage"], write=["Front desk"], js=True, migrate=load_sizes,
    global_search=["reservations"],
    tables=[
        table("reservations", "Reservation", "Reservations", [
            F("conf_no", "Confirmation", readonly=True, list=True),
            F("account_id", "Guest", "ref", ref="accounts", readonly=True, list=True),
            F("site_id", "Site", "ref", ref="sites", readonly=True, list=True),
            F("arrive", "Arrive", "date", readonly=True, list=True), F("depart", "Depart", "date", readonly=True, list=True),
            F("nights", "Nights", "int", readonly=True, list=True),
            F("use_type", "Use", "select", options=["Shareholder", "Paid"], readonly=True, list=True),
            F("status", "Status", "select", options=ST, readonly=True, list=True),
            F("source", "Booked by", "select", options=["Front desk", "Online"], readonly=True),
            F("free_prime", "Free prime nights", "int", readonly=True), F("free_nonprime", "Free non-prime nights", "int", readonly=True),
            F("trailer_id", "RV on file", "ref", ref="trailers", readonly=True), F("rv_kind", "RV type", readonly=True), F("rv_slides", "Slide-outs", readonly=True), F("rv_desc", "RV"), F("rv_length", "RV length (ft)", "num", readonly=True),
            F("guests", "Guests", "int", readonly=True), F("pets", "Pets", "int"),
            F("subtotal", "Site charges", "money", readonly=True), F("tax", "Taxes", "money", readonly=True), F("fees", "Fees", "money", readonly=True),
            F("total", "Total", "money", readonly=True, list=True),
            F("hold_until", "Hold until", "datetime", readonly=True), F("override_note", "Rule override", readonly=True),
            F("cancel_note", "Cancel note", readonly=True), F("notes", "Notes", "long"),
        ], title="conf_no", key="conf_no", sort="arrive DESC, id DESC", no_create=True, decorate=decorate,
            no_delete="Reservations are kept for the record. Cancel it instead."),
        table("payments", "Payment", "Payments", [
            F("date", "Date", "date", list=True), F("account_id", "Account", "ref", ref="accounts", readonly=True, list=True),
            F("reservation_id", "Reservation", "ref", ref="reservations", list=True), F("trailer_id", "Stored RV", "ref", ref="trailers", list=True),
            F("kind", "Kind", "select", options=["Payment", "Refund"], default="Payment", list=True),
            F("amount", "Amount", "money", required=True, list=True),
            F("method", "Method", "select", options=["Card terminal", "Cash", "Check", "Online", "Account credit"], required=True, list=True),
            F("ref", "Check or receipt no.", list=True, help="Never a card number"),
            F("paid_through", "Storage paid through", "date"), F("notes", "Notes"),
        ], title="kind || ' ' || printf('$%.2f', amount)", before_save=before_payment, after_save=after_payment,
            no_delete="Payments are kept for the record. Enter a refund instead."),
        table("sites", "Site", "Sites", [
            F("number", "Site no.", required=True, list=True), F("loop", "Area", list=True),
            F("max_length", "Site length (ft)", "int", list=True), F("longer_ok", "Longer RVs may fit", "bool", list=True, help="The map shows these as 42 ft or more"), F("amps", "Power", "select", options=["30", "50", "30/50"], default="30/50", list=True),
            F("max_stay", "Night limit", "int", list=True), F("rate_add", "Added per night", "money", list=True),
            F("status", "Status", "select", options=["Open", "Closed for repair", "Held by office"], default="Open", list=True),
            F("notes", "Notes", "long"),
        ], title="'Site ' || number", key="number", sort="CAST(number AS INTEGER), number"),
        table("rates", "Rate", "Rates", [
            F("cls", "Nights", "select", options=["Prime", "Non-prime"], required=True, list=True),
            F("start", "Starts", "date", required=True, list=True), F("nightly", "Per night", "money", required=True, list=True),
            F("notes", "Notes", list=True),
        ], title="cls || ' from ' || start", sort="start DESC, cls"),
    ],
    settings=[
        dict(key="book_ahead_months", label="Months ahead booking opens (1st of the month)", type="int", default=6),
        dict(key="open_dates", label="Different opening dates", type="long", default="2027-07=2027-01-02", help="One per line: month=opening date"),
        dict(key="prime_lead_days", label="Days' head start to run into an unopened prime month", type="int", default=5),
        dict(key="max_stay", label="Longest stay in nights", type="int", default=29),
        dict(key="max_guests", label="Most people on a site", type="int", default=8),
        dict(key="weekend_minimum", label="Weekends need both Friday and Saturday", type="bool", default=True),
        dict(key="free_site_cap", label="Most sites used by shareholders' free nights on one night", type="int", default=225),
        dict(key="tax_bed", label="City bed tax %", type="num", default=11.0), dict(key="tax_lodging", label="Lodging district fee %", type="num", default=1.5),
        dict(key="tax_tourism", label="Tourism marketing district fee %", type="num", default=2.0),
        dict(key="refund_days", label="Days' notice needed for a refund", type="int", default=10),
        dict(key="change_fee", label="Fee for a cancellation or date change", type="money", default=10.0),
        dict(key="hold_hours", label="Hours an unpaid online request is held", type="int", default=24),
    ],
    nav=[
        dict(group="Reservations", label="Site map", page="p/map"),
        dict(group="Reservations", label="Site chart", page="p/tape"),
        dict(group="Reservations", label="Reservations", page="t/reservations"),
        dict(group="Reservations", label="Payments", page="t/payments"),
        dict(group="Setup", label="Sites", page="t/sites"),
        dict(group="Setup", label="Rates", page="t/rates"),
    ],
)
