"""Share certificates, transfers and each shareholder's free nights."""
from flask import g, jsonify, request

from core import db
from core.auth import hash_pw, need_write, staff_only
from core.registry import F, Problem, table
from modules.contacts.module import add_role


def benefit_year(con, d):
    """The benefit year a date falls in, named by the year it starts."""
    m, day = map(int, db.setting(con, "benefit_year_start").split("-"))
    return d.year if (d.month, d.day) >= (m, day) else d.year - 1


def year_bounds(con, y):
    s = db.setting(con, "benefit_year_start")
    return f"{y}-{s}", f"{y + 1}-{s}"


def balances(con, account_id, year, skip_reservation=0):
    n = db.val(con, "SELECT COUNT(*) FROM shares WHERE account_id=? AND status='Active'", (account_id,))
    lo, hi = year_bounds(con, year)
    used = {r["cls"]: r["n"] for r in con.execute(
        """SELECT n.cls, COUNT(*) n FROM reservation_nights n JOIN reservations r ON r.id=n.reservation_id
           WHERE r.account_id=? AND n.free=1 AND n.night>=? AND n.night<? AND r.id<>? GROUP BY n.cls""", (account_id, lo, hi, skip_reservation))}
    traded = db.val(con, "SELECT IFNULL(SUM(prime_given),0) FROM night_trades WHERE account_id=? AND year=?", (account_id, year))
    gained = db.val(con, "SELECT IFNULL(SUM(nonprime_received),0) FROM night_trades WHERE account_id=? AND year=?", (account_id, year))
    p = n * db.setting(con, "prime_nights") - traded
    q = n * db.setting(con, "nonprime_nights") + gained
    up, uq = used.get("Prime", 0), used.get("Non-prime", 0)
    return dict(year=year, shares=n, prime=p, prime_used=up, prime_left=p - up, nonprime=q, nonprime_used=uq,
                nonprime_left=q - uq, traded=traded, gained=gained)


def before_share(con, row, old):
    if row.get("cert_no") and db.val(con, "SELECT 1 FROM shares WHERE cert_no=? AND id<>?", (row["cert_no"], old["id"] if old else 0)):
        raise Problem(f"Certificate {row['cert_no']} is already on file.")
    if (row.get("status") or (old or {}).get("status")) == "Active" and (not old or old["status"] != "Active"):
        if db.val(con, "SELECT COUNT(*) FROM shares WHERE status='Active'") >= db.setting(con, "shares_authorized"):
            raise Problem("Every authorized share is already issued.")


def after_share(con, row, old, user):
    if row["account_id"] and row["status"] == "Active":
        add_role(con, row["account_id"], "Shareholder")


def before_transfer(con, row, old):
    if old and old["status"] == "Recorded":
        raise Problem("This transfer is recorded and can't be changed. Enter a new transfer to correct it.")
    share = db.one(con, "SELECT * FROM shares WHERE id=?", (row.get("share_id") or (old or {}).get("share_id"),))
    row["from_id"] = share["account_id"]
    if row.get("to_id", (old or {}).get("to_id")) == share["account_id"]:
        raise Problem("The new owner is already the holder of this share.")


def after_transfer(con, row, old, user):
    if row["status"] == "Recorded":
        db.update(con, "shares", row["share_id"], {"account_id": row["to_id"], "acquired": row["date"], "price": row["price"],
                                                 "vesting": row["vesting"]})
        add_role(con, row["to_id"], "Shareholder")
        db.log(con, user, "transferred", "shares", row["share_id"], {"from": row["from_id"], "to": row["to_id"]})


def before_trade(con, row, old):
    acct = row.get("account_id") or old["account_id"]
    year = row.get("year") or (old or {}).get("year") or benefit_year(con, db.today())
    row["year"] = year
    give = row.get("prime_given") if "prime_given" in row else old["prime_given"]
    if not give or give < 1:
        raise Problem("Enter how many prime nights to trade.")
    b = balances(con, acct, year)
    already = old["prime_given"] if old else 0
    if give > b["prime_left"] + already:
        raise Problem(f"Only {b['prime_left'] + already} prime nights are left to trade.")
    ratio = db.setting(con, "trade_ratio")
    if ratio <= 0:
        raise Problem("Trading prime nights is turned off in Settings.")
    row["nonprime_received"] = int(give * ratio)
    if old and row["nonprime_received"] < old["nonprime_received"] - b["nonprime_left"]:
        raise Problem("Some of the non-prime nights from this trade are already used.")


def before_untrade(con, old):
    if balances(con, old["account_id"], old["year"])["nonprime_left"] < old["nonprime_received"]:
        raise Problem("Some of the non-prime nights from this trade are already used.")


def register(bp):
    @bp.get("/api/shareholders/balances")
    @staff_only
    def all_balances():
        with db.read() as con:
            y = request.args.get("year", type=int) or benefit_year(con, db.today())
            ids = db.rows(con, """SELECT DISTINCT a.id, a.name, a.account_no, a.phone, a.email, EXISTS(SELECT 1 FROM portal_pins p WHERE p.account_id=a.id) AS online
                                  FROM accounts a JOIN shares s ON s.account_id=a.id AND s.status='Active' ORDER BY a.name""")
            return jsonify(year=y, rows=[{**a, **balances(con, a["id"], y)} for a in ids])

    @bp.get("/api/shareholders/<int:aid>/balance")
    @staff_only
    def one_balance(aid):
        with db.read() as con:
            y = request.args.get("year", type=int) or benefit_year(con, db.today())
            return jsonify(years=[balances(con, aid, y), balances(con, aid, y + 1)])

    @bp.post("/api/shareholders/<int:aid>/pin")
    @staff_only
    def set_pin(aid):
        need_write("shareholders")
        pin = str(request.json.get("pin", ""))
        if not (pin.isdigit() and 6 <= len(pin) <= 12):
            raise Problem("Use 6 to 12 digits.")
        with db.write() as con:
            con.execute("INSERT OR REPLACE INTO portal_pins VALUES(?,?)", (aid, hash_pw(pin)))
            db.log(con, g.user["username"], "set online PIN", "accounts", aid)
        return jsonify(ok=True)


MODULE = dict(
    key="shareholders", label="Shareholders", order=20, requires=["contacts"], write=["Front desk"], js=True,
    global_search=["shares"],
    tables=[
        table("shares", "Share", "Shares", [
            F("cert_no", "Certificate no.", required=True, list=True),
            F("account_id", "Holder", "ref", ref="accounts", required=True, list=True),
            F("vesting", "Vesting", list=True, help="Name exactly as it appears on the certificate"),
            F("acquired", "Acquired", "date", list=True), F("price", "Price paid", "money", list=True),
            F("status", "Status", "select", options=["Active", "Lost certificate", "Repurchased", "Cancelled"], default="Active", list=True),
            F("notes", "Notes", "long"),
        ], title="'Certificate ' || cert_no", key="cert_no", sort="CAST(cert_no AS INTEGER)", before_save=before_share, after_save=after_share),
        table("share_transfers", "Share transfer", "Share transfers", [
            F("share_id", "Share", "ref", ref="shares", required=True, list=True),
            F("from_id", "From", "ref", ref="accounts", readonly=True, list=True),
            F("to_id", "New owner", "ref", ref="accounts", required=True, list=True),
            F("kind", "Reason", "select", options=["Sale", "Inheritance", "Gift", "Vesting change", "Repurchase"], default="Sale", list=True),
            F("date", "Effective date", "date", required=True, list=True), F("price", "Price", "money", list=True),
            F("vesting", "New vesting"),
            F("status", "Status", "select", options=["Requested", "Documents in", "Approved", "Recorded", "Declined"], default="Requested",
              list=True, help="Recorded moves the share to the new owner and can't be undone"),
            F("notes", "Notes", "long"),
        ], title="'Transfer ' || date", before_save=before_transfer, after_save=after_transfer,
            board=dict(field="status", cards=["share_id", "from_id", "to_id", "date"]), no_delete="Transfers are kept for the record. Mark it Declined instead."),
        table("night_trades", "Night trade", "Night trades", [
            F("account_id", "Shareholder", "ref", ref="accounts", required=True, list=True),
            F("year", "Benefit year", "int", list=True, help="Leave blank for the current year"),
            F("prime_given", "Prime nights given up", "int", required=True, list=True),
            F("nonprime_received", "Non-prime nights received", "int", readonly=True, list=True),
            F("notes", "Notes", "long"),
        ], title="prime_given || ' prime for ' || nonprime_received || ' non-prime'", before_save=before_trade, before_delete=before_untrade),
    ],
    settings=[
        dict(key="prime_nights", label="Free prime nights per share", type="int", default=25),
        dict(key="nonprime_nights", label="Free non-prime nights per share", type="int", default=20),
        dict(key="trade_ratio", label="Non-prime nights received for each prime night traded", type="int", default=2,
             help="Confirm against the shareholder rules. 0 turns trading off."),
        dict(key="benefit_year_start", label="Benefit year starts (MM-DD)", type="text", default="01-01"),
        dict(key="shares_authorized", label="Authorized shares", type="int", default=1800),
    ],
    nav=[
        dict(group="People", label="Shareholders", page="p/shareholders"),
        dict(group="Shareholders", label="Share register", page="t/shares"),
        dict(group="Shareholders", label="Share transfers", page="b/share_transfers"),
        dict(group="Shareholders", label="Night trades", page="t/night_trades"),
    ],
)
