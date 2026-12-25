"""The front page and saved reports."""
from datetime import timedelta

from flask import g, jsonify

from core import db
from core.auth import staff_only
from core.registry import F, table


def register(bp):
    @bp.get("/api/dashboard")
    @staff_only
    def dashboard():
        t = db.today()
        iso, out = t.isoformat(), {"today": t.isoformat()}
        with db.write() as con:
            if "reservations" not in g.disabled:
                from modules.reservations.rules import expire_holds
                expire_holds(con)
        with db.read() as con:
            if "reservations" not in g.disabled:
                q = """SELECT r.id, r.conf_no, r.arrive, r.depart, r.status, r.use_type, r.hold_until, r.total, a.name, s.number site FROM reservations r
                       JOIN accounts a ON a.id=r.account_id JOIN sites s ON s.id=r.site_id WHERE """
                out["arrivals"] = db.rows(con, q + "r.arrive=? AND r.status IN ('Pending','Confirmed','Checked in') ORDER BY a.name", (iso,))
                out["departures"] = db.rows(con, q + "r.depart=? AND r.status IN ('Confirmed','Checked in','Checked out') ORDER BY a.name", (iso,))
                out["holds"] = db.rows(con, q + "r.status='Pending' ORDER BY r.hold_until")
                out["sites"] = db.val(con, "SELECT COUNT(*) FROM sites WHERE status='Open'")
                out["cap"] = db.setting(con, "free_site_cap")
                got = {r[0]: r for r in con.execute("SELECT night, COUNT(*), SUM(free) FROM reservation_nights WHERE night>=? AND night<? GROUP BY night", (iso, str(t + timedelta(42))))}
                cal = {r[0]: r for r in con.execute("SELECT night, cls, label FROM calendar_nights WHERE night>=? AND night<?", (iso, str(t + timedelta(42))))}
                out["ahead"] = [dict(night=n, booked=(got.get(n) or [0, 0, 0])[1], free=(got.get(n) or [0, 0, 0])[2] or 0, cls=(cal.get(n) or [0, "Non-prime"])[1],
                                     label=(cal.get(n) or [0, 0, None])[2]) for n in ((t + timedelta(i)).isoformat() for i in range(42))]
            if "storage" not in g.disabled:
                out["tows"] = db.rows(con, """SELECT m.id, m.kind, m.time, m.status, m.driver, IFNULL(t.year||' ','')||t.make||' '||IFNULL(t.model,'') rv, a.name owner, s.code space, si.number site
                    FROM moves m JOIN trailers t ON t.id=m.trailer_id JOIN accounts a ON a.id=t.account_id LEFT JOIN spaces s ON s.id=t.space_id LEFT JOIN sites si ON si.id=m.site_id
                    WHERE m.date=? AND m.status<>'Cancelled' ORDER BY m.time""", (iso,))
                out["storage"] = dict(spaces=db.val(con, "SELECT COUNT(*) FROM spaces WHERE status='Open'"), taken=db.val(con, "SELECT COUNT(*) FROM trailers WHERE space_id IS NOT NULL"),
                                      waiting=db.val(con, "SELECT COUNT(*) FROM storage_waitlist WHERE status='Waiting'"))
            if "grounds" not in g.disabled:
                out["grounds"] = db.one(con, "SELECT COUNT(*) n, IFNULL(SUM(priority='Unsafe'),0) unsafe FROM grounds_jobs WHERE status NOT IN ('Done','Cancelled','Site rule added')")
            if "care" not in g.disabled:
                from modules.care.module import overview
                ov = overview(con, True, "activity" not in g.disabled)
                out["care"] = {k: sum(1 for x in ov if x[k] == "bad") for k in ("reg", "tires", "work", "idle")}
                out["worst"] = [{k: x[k] for k in ("id", "rv", "owner", "space", "flags", "health")} for x in ov[:8] if x["health"] != "ok"]
            if "activity" not in g.disabled:
                out["reads"] = db.val(con, "SELECT COUNT(*) FROM trailer_events WHERE source='Camera' AND at>=?", (str(t - timedelta(6)),))
                out["cameras"] = db.val(con, "SELECT COUNT(*) FROM cameras")
                out["unplanned"] = db.rows(con, """SELECT e.id, e.at, e.detail, e.trailer_id, IFNULL(t.year||' ','')||t.make||' '||IFNULL(t.model,'') rv FROM trailer_events e
                    JOIN trailers t ON t.id=e.trailer_id WHERE e.unplanned=1 AND IFNULL(e.reviewed,0)=0 ORDER BY e.at DESC LIMIT 5""")
            out["tasks"] = db.rows(con, "SELECT x.id, x.subject, x.due, x.kind, a.name FROM activities x LEFT JOIN accounts a ON a.id=x.account_id WHERE x.status<>'Done' ORDER BY IFNULL(x.due,'9999') LIMIT 8")
        return jsonify(out)


MODULE = dict(
    key="reports", label="Reports", order=80, write=["Front desk", "Storage yard"], js=True,
    tables=[table("saved_reports", "Saved report", "Saved reports", [
        F("name", "Name", required=True, list=True), F("tname", "List", required=True, list=True), F("spec", "Set-up", "long"), F("made_by", "Made by", list=True),
    ], sort="name")],
    nav=[dict(group="Desk", label="Today", page="p/today"), dict(group="Desk", label="Reports", page="p/reports")],
)
