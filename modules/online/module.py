"""Online reservations for the public and for shareholders. Served on its own port, away from the staff CRM."""
import re
import time
from datetime import date, timedelta

from flask import Blueprint, g, jsonify, request, session

from core import db
from core.auth import check_login
from core.registry import Problem
from modules.calendar.module import night_info, published
from modules.grounds.module import RV_TYPES, SLIDES
from modules.reservations import rules
from modules.reservations.module import free_sites
from modules.shareholders.module import balances, benefit_year

portal = Blueprint("portal", __name__)


@portal.before_request
def is_open():
    if "online" in g.disabled:
        raise Problem("Online reservations are closed right now. Please call the office.", 503)


def slow_down(what, most, minutes):
    who = f"{what}:{request.remote_addr}"
    with db.write() as con:
        con.execute("DELETE FROM attempts WHERE at<?", (time.time() - 3600,))
        if db.val(con, "SELECT COUNT(*) FROM attempts WHERE who=? AND at>?", (who, time.time() - minutes * 60)) >= most:
            raise Problem("Too many requests. Please wait a while or call the office.", 429)
        con.execute("INSERT INTO attempts VALUES(?,?)", (who, time.time()))


def member(con):
    a = session.get("member")
    return db.one(con, """SELECT * FROM accounts WHERE id=? AND status='Active' AND EXISTS(SELECT 1 FROM portal_pins p WHERE p.account_id=accounts.id)""", (a,)) if a else None


@portal.get("/api/info")
def info():
    with db.read() as con:
        t = db.today()
        a, b = t.replace(day=1), date(t.year + 1, 12, 31)
        S = lambda k: db.setting(con, k)
        m = member(con)
        opens = []
        for i in range(13):
            y, mo = (t.year * 12 + t.month - 1 + i) // 12, (t.month - 1 + i) % 12 + 1
            opens.append(dict(month=f"{y}-{mo:02d}", opens=rules.month_opens(con, y, mo).isoformat()))
        return jsonify(resort=S("resort_name"), phone=S("resort_phone"), live=S("online_live"), message=S("online_message"), today=t.isoformat(),
                       nights=night_info(con, a, b + timedelta(1)), years=[y for y in (t.year, t.year + 1) if published(con, y)], opens=opens,
                       refund_days=S("refund_days"), change_fee=S("change_fee"), hold_hours=S("hold_hours"), max_guests=S("max_guests"), member=me(con, m))


def me(con, m):
    if not m:
        return None
    y = benefit_year(con, db.today())
    res = db.rows(con, """SELECT r.id, r.conf_no, r.arrive, r.depart, r.nights, r.status, r.use_type, r.total, r.free_prime, r.free_nonprime, s.number site,
                          IFNULL((SELECT SUM(CASE WHEN kind='Refund' THEN -amount ELSE amount END) FROM payments p WHERE p.reservation_id=r.id),0) paid
                          FROM reservations r JOIN sites s ON s.id=r.site_id WHERE r.account_id=? AND r.depart>=? ORDER BY r.arrive""", (m["id"], (db.today() - timedelta(365)).isoformat()))
    rvs = []
    if "storage" not in g.disabled:
        from modules.care.module import overview
        ids = {r["id"] for r in db.rows(con, "SELECT id FROM trailers WHERE account_id=?", (m["id"],))}
        keep = ("id", "rv", "length", "kind", "slides", "plate", "location", "lot", "space", "reg", "reg_expires", "tires", "tire_age", "open_work", "last_moved", "paid_through")
        rvs = [{k: x[k] for k in keep} for x in overview(con) if x["id"] in ids]
    return dict(name=m["name"], account_no=m["account_no"], balances=[balances(con, m["id"], y), balances(con, m["id"], y + 1)], reservations=res, rvs=rvs)


@portal.post("/api/signin")
def signin():
    j = request.json
    slow_down("signin", 30, 15)
    no = str(j.get("account_no") or "").strip()[:20]
    with db.read() as con:
        a = db.one(con, "SELECT a.id, p.pw FROM accounts a JOIN portal_pins p ON p.account_id=a.id WHERE a.account_no=? AND a.status='Active'", (no,))
    if not check_login("member:" + no, a and a["pw"], str(j.get("pin") or "")):
        raise Problem("That account number and PIN don't match.", 401)
    session.clear()
    session["member"] = a["id"]
    return jsonify(ok=True)


@portal.post("/api/signout")
def signout():
    session.clear()
    return jsonify(ok=True)


@portal.get("/api/availability")
def availability():
    a, b = rules.parse(request.args.get("arrive"), request.args.get("depart"))
    ln = min(request.args.get("length", 0, float), 99)
    free = request.args.get("free") == "1"
    with db.write() as con:
        rules.expire_holds(con)
    with db.read() as con:
        m = member(con)
        q = rules.quote(con, m["id"] if m else None, None, str(a), str(b), free and bool(m), ln, online=True)
        from modules.grounds.module import screen_sites
        rv = dict(kind=request.args.get("kind"), slides=request.args.get("slides"), length=ln)
        sites = [] if q["stop"] or q["rules"] else [s for s in screen_sites(con, free_sites(con, a, b, ln), rv, True) if not s.pop("broken")]
        for s in sites:
            s.pop("max_stay")
        q.pop("balances")
        return jsonify(quote=q, sites=sites)


@portal.post("/api/book")
def book():
    slow_down("book", 8, 60)
    j = request.json
    if j.get("website"):  # hidden box only a robot fills in
        raise Problem("Please call the office to finish this reservation.")
    if not j.get("agree"):
        raise Problem("Please check the box to accept the cancellation terms.")
    with db.write() as con:
        if not db.setting(con, "online_live"):
            raise Problem("Online booking isn't switched on yet. Please call the office.", 503)
        m = member(con)
        rv = None
        if m:
            acct = m["id"]
            if j.get("trailer_id"):
                rv = db.val(con, "SELECT id FROM trailers WHERE id=? AND account_id=?", (j["trailer_id"], acct))
        else:
            name, email, phone = [(str(j.get(k) or "")).strip()[:120] for k in ("name", "email", "phone")]
            if len(name) < 3 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) or len(re.sub(r"\D", "", phone)) < 10:
                raise Problem("Please enter your name, email address and phone number.")
            # A new account every time: a stranger typing someone's email must not touch that person's record. Staff merge if needed.
            acct = db.insert(con, "accounts", dict(name=name, email=email, phone=phone, roles="Customer", status="Active", source="Online booking",
                                                   account_no=str(int(db.val(con, "SELECT MAX(CAST(account_no AS INTEGER)) FROM accounts") or 10000) + 1)))
        if db.val(con, "SELECT COUNT(*) FROM reservations WHERE account_id=? AND status='Pending'", (acct,)) >= 3:
            raise Problem("You already have three unpaid requests. Please call the office.")
        data = dict(account_id=acct, site_id=j.get("site_id"), arrive=j.get("arrive"), depart=j.get("depart"), use_free=bool(j.get("free")) and bool(m), trailer_id=rv,
                    rv_length=j.get("rv_length"), rv_kind=j.get("rv_kind") if j.get("rv_kind") in RV_TYPES else None,
                    rv_slides=j.get("rv_slides") if j.get("rv_slides") in SLIDES else None, rv_desc=str(j.get("rv_desc") or "")[:120], guests=j.get("guests"), pets=j.get("pets"),
                    notes=str(j.get("notes") or "")[:1000], deliver=bool(j.get("deliver")) and bool(rv))
        try:
            float(data["rv_length"] or 0), int(data["guests"] or 1), int(data["pets"] or 0)
        except (TypeError, ValueError):
            raise Problem("RV length, guests and pets need to be numbers.")
        if not rv and not float(data["rv_length"] or 0) > 0:
            raise Problem("Please enter your RV's length.")
        if not rv and not (data["rv_kind"] and data["rv_slides"]):
            raise Problem("Please pick your RV's type and slide-outs, so we can be sure the site fits.")
        rid, q = rules.book(con, data, "online", online=True, status="Pending")
        if q["total"] == 0:
            db.update(con, "reservations", rid, {"status": "Confirmed"})
        else:
            from datetime import datetime
            db.update(con, "reservations", rid, {"hold_until": (datetime.now(db.TZ) + timedelta(hours=db.setting(con, "hold_hours"))).strftime("%Y-%m-%d %H:%M:%S")})
        db.insert(con, "activities", dict(account_id=acct, kind="Task", subject="Online booking: " + ("confirm set-up" if q["total"] == 0 else "collect payment"),
                                          due=db.today().isoformat(), status="Open"))
        r = db.one(con, "SELECT conf_no,arrive,depart,status,total,hold_until FROM reservations WHERE id=?", (rid,))
    return jsonify(reservation=r)


@portal.post("/api/lookup")
def lookup():
    """Guests check on a booking with the confirmation number and the email they used."""
    slow_down("lookup", 15, 15)
    with db.read() as con:
        r = db.one(con, """SELECT r.conf_no,r.arrive,r.depart,r.status,r.total,r.hold_until,s.number site FROM reservations r JOIN accounts a ON a.id=r.account_id JOIN sites s ON s.id=r.site_id
                           WHERE r.conf_no=? COLLATE NOCASE AND a.email=? COLLATE NOCASE""", (str(request.json.get("conf_no") or "").strip(), str(request.json.get("email") or "").strip()))
    if not r:
        raise Problem("No reservation matches that number and email.", 404)
    return jsonify(reservation=r)


@portal.post("/api/cancel")
def cancel():
    with db.write() as con:
        m = member(con)
        if not m:
            raise Problem("Please sign in.", 401)
        r = db.one(con, "SELECT * FROM reservations WHERE id=? AND account_id=?", (request.json.get("id"), m["id"]))
        if not r:
            raise Problem("That reservation wasn't found.", 404)
        t = rules.cancel(con, r, "online", "Cancelled online")
        if t["refund"]:
            db.insert(con, "activities", dict(account_id=m["id"], kind="Task", subject=f"Refund ${t['refund']:.2f} for {r['conf_no']}", due=db.today().isoformat(), status="Open"))
    return jsonify(t)


MODULE = dict(
    key="online", label="Online reservations", order=45, requires=["reservations"], write=[],
    settings=[
        dict(key="online_live", label="Take online bookings", type="bool", default=False, help="While this is off, visitors can check dates but not book"),
        dict(key="online_message", label="Message at the top of the booking page", type="long", default=""),
    ],
    nav=[dict(group="Reservations", label="Online booking page", page="portal")],
)
