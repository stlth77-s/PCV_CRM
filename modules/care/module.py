"""Trailer care: registration, tire dates, maintenance and repairs."""
from datetime import date, timedelta

from flask import g, jsonify

from core import db
from core.auth import staff_only
from core.registry import F, Problem, table


def tire_made(dot):
    """Last four digits of the DOT number: week, then year. 2319 is the 23rd week of 2019."""
    dot = "".join(c for c in str(dot or "") if c.isalnum())[-4:]
    if not (len(dot) == 4 and dot.isdigit() and 1 <= int(dot[:2]) <= 53):
        raise Problem("Enter the last four digits of the DOT number, week then year. 2319 means week 23 of 2019.")
    d = date(2000 + int(dot[2:]), 1, 1) + timedelta(weeks=int(dot[:2]) - 1)
    if d > db.today() + timedelta(7):
        raise Problem("That tire date is in the future. Enter the week first, then the year.")
    return dot, d


def before_tire(con, row, old):
    if row.get("dot"):
        row["dot"], d = tire_made(row["dot"])
        row["made"] = d.isoformat()
    now = {**(old or {}), **row}
    if now.get("status") == "On RV" and db.val(con, "SELECT 1 FROM tires WHERE trailer_id=? AND position=? AND status='On RV' AND id<>?",
                                             (now["trailer_id"], now["position"], old["id"] if old else 0)):
        raise Problem(f"There's already a {now['position'].lower()} tire on this RV. Mark the old one replaced first.")


def after_work(con, row, old, user):
    """A finished repeating job puts the next one on the board."""
    if row["status"] == "Done" and (not old or old["status"] != "Done"):
        if not row["completed"]:
            db.update(con, "work_orders", row["id"], {"completed": db.today().isoformat()})
        if row["repeat_months"]:
            d = date.fromisoformat(row["completed"] or db.today().isoformat())
            m = d.year * 12 + d.month - 1 + row["repeat_months"]
            due = date(m // 12, m % 12 + 1, min(d.day, 28)).isoformat()
            db.insert(con, "work_orders", {k: row[k] for k in ("trailer_id", "kind", "title", "vendor_id", "repeat_months", "priority")} | dict(status="Requested", due=due))


def overview(con, care=True, activity=True):
    """One line per active RV with its registration, tires, repairs and time sitting. Worst first."""
    t0 = db.today()
    iso = t0.isoformat()
    S = lambda k: db.setting(con, k)
    soon = (t0 + timedelta(S("reg_warn_days"))).isoformat()
    watch, old = S("tire_watch"), S("tire_replace")
    i1, i2, i3 = S("idle_watch"), S("idle_alert"), S("idle_serious")
    tires = {r[0]: r for r in con.execute("SELECT trailer_id, MIN(made), COUNT(*), MAX(condition='Unsafe') FROM tires WHERE status='On RV' GROUP BY trailer_id")}
    work = dict(con.execute("SELECT trailer_id, COUNT(*) FROM work_orders WHERE status NOT IN ('Done','Cancelled') GROUP BY trailer_id").fetchall())
    late = {r[0] for r in con.execute("SELECT DISTINCT trailer_id FROM work_orders WHERE status NOT IN ('Done','Cancelled') AND due<?", (iso,))}
    unsafe = {r[0] for r in con.execute("SELECT DISTINCT trailer_id FROM work_orders WHERE status NOT IN ('Done','Cancelled') AND priority='Unsafe to tow'")}
    ev = {r[0]: r for r in con.execute("SELECT trailer_id, MAX(at), COUNT(DISTINCT CASE WHEN at>=? THEN substr(at,1,10) END) FROM trailer_events WHERE counts=1 GROUP BY trailer_id", ((t0 - timedelta(365)).isoformat(),))}
    look = dict(con.execute("SELECT trailer_id, MAX(at) FROM trailer_events WHERE kind='Inspected' GROUP BY trailer_id").fetchall())
    out = []
    for r in db.rows(con, """SELECT t.id, t.account_id, a.name owner, a.phone, a.email, t.year, t.make, t.model, t.length, t.kind, t.slides, t.plate, t.reg_state, t.reg_expires, t.non_op,
                             t.ins_expires, t.location, t.stored_since, t.paid_through, t.idle_ok, s.code space, l.name lot, l.id lot_id FROM trailers t JOIN accounts a ON a.id=t.account_id
                             LEFT JOIN spaces s ON s.id=t.space_id LEFT JOIN lots l ON l.id=s.lot_id WHERE t.status='Active'"""):
        flags, x = [], r
        x["rv"] = " ".join(str(v) for v in (r["year"], r["make"], r["model"]) if v)
        # Registration
        x["reg"] = "ok"
        if not r["reg_expires"]:
            x["reg"] = "none"
        elif r["reg_expires"] < iso:
            x["reg"] = "ok" if r["non_op"] else "bad"
        elif r["reg_expires"] <= soon:
            x["reg"] = "warn"
        x["ins"] = "none" if not r["ins_expires"] else "bad" if r["ins_expires"] < iso else "warn" if r["ins_expires"] <= soon else "ok"
        # Tires go by the oldest one on the RV
        tr = tires.get(r["id"])
        x["tire_made"], x["tire_count"] = (tr[1], tr[2]) if tr else (None, 0)
        x["tire_age"] = round((t0 - date.fromisoformat(tr[1])).days / 365.25, 1) if tr and tr[1] else None
        x["tires"] = "none" if x["tire_age"] is None else "bad" if tr[3] or x["tire_age"] >= old else "warn" if x["tire_age"] >= watch else "ok"
        x["open_work"] = work.get(r["id"], 0)
        x["work"] = "bad" if r["id"] in unsafe else "warn" if r["id"] in late else "ok"
        # Sitting: days since it last moved, or since it was put in storage
        e = ev.get(r["id"])
        last = max([d for d in ((e[1] or "")[:10] if e else "", r["stored_since"] or "") if d] or [None], key=lambda v: v or "")
        x["last_moved"], x["moves_12m"] = (e[1][:10] if e else None), (e[2] if e else 0)
        x["last_look"] = (look.get(r["id"]) or "")[:10] or None
        x["idle_days"] = (t0 - date.fromisoformat(last)).days if last and r["location"] == "Storage" else 0 if r["location"] != "Storage" else None
        d = x["idle_days"]
        agreed = bool(r["idle_ok"] and r["idle_ok"] >= iso)
        x["idle"] = "none" if d is None else "ok" if agreed or d < i1 else "watch" if d < i2 else "warn" if d < i3 else "bad"
        x["agreed"] = agreed
        x["rent"] = "none" if not r["paid_through"] else "bad" if r["paid_through"] < (t0 - timedelta(30)).isoformat() else "warn" if r["paid_through"] < iso else "ok"
        if care:
            flags += {"bad": ["Registration expired"], "warn": ["Registration due"]}.get(x["reg"], [])
            flags += {"bad": ["Tires too old or unsafe"], "warn": ["Tires aging"]}.get(x["tires"], [])
            flags += {"bad": ["Unsafe to tow"], "warn": ["Repair overdue"]}.get(x["work"], [])
        if activity:
            flags += {"bad": [f"Sitting {d} days"], "warn": [f"Sitting {d} days"]}.get(x["idle"], [])
        ks = [x[k] for k, on in (("reg", care), ("tires", care), ("work", care), ("idle", activity)) if on]
        x["flags"], x["health"] = flags, "bad" if "bad" in ks else "warn" if "warn" in ks else "ok"
        out.append(x)
    rank = {"bad": 0, "warn": 1, "ok": 2}
    out.sort(key=lambda x: (rank[x["health"]], -len(x["flags"]), -(x["idle_days"] or 0)))
    return out


def register(bp):
    @bp.get("/api/care/overview")
    @staff_only
    def care_overview():
        with db.read() as con:
            return jsonify(rows=overview(con, True, "activity" not in g.disabled))


MODULE = dict(
    key="care", label="Trailer care", order=60, requires=["storage"], write=["Front desk", "Storage yard"], js=True,
    tables=[
        table("tires", "Tire", "Tires", [
            F("trailer_id", "RV", "ref", ref="trailers", required=True, list=True),
            F("position", "Position", "select", options=["Left front", "Left rear", "Right front", "Right rear", "Left middle", "Right middle",
                                                         "Left rear inner", "Right rear inner", "Spare"], required=True, list=True),
            F("dot", "DOT date code", required=True, list=True, help="Last four digits on the sidewall, like 2319"),
            F("made", "Made about", "date", readonly=True, list=True),
            F("condition", "Condition", "select", options=["Good", "Worn", "Cracking", "Unsafe"], default="Good", list=True),
            F("tread", "Tread (32nds)", "int"), F("psi", "Pressure (psi)", "int"), F("checked", "Last checked", "date", list=True),
            F("status", "Status", "select", options=["On RV", "Replaced"], default="On RV", list=True), F("replaced", "Replaced on", "date"),
            F("brand", "Brand and size"), F("notes", "Notes"),
        ], title="position || ' · ' || dot", sort="status, made", before_save=before_tire),
        table("work_orders", "Maintenance or repair", "Maintenance and repairs", [
            F("trailer_id", "RV", "ref", ref="trailers", required=True, list=True),
            F("kind", "Kind", "select", options=["Maintenance", "Repair", "Inspection", "Wash", "Winterize"], default="Maintenance", required=True, list=True),
            F("title", "What needs doing", required=True, list=True),
            F("priority", "Priority", "select", options=["Normal", "Soon", "Unsafe to tow"], default="Normal", list=True),
            F("status", "Status", "select", options=["Requested", "Waiting for owner OK", "Scheduled", "In the shop", "Waiting for parts", "Done", "Cancelled"],
              default="Requested", list=True),
            F("due", "Due", "date", list=True), F("vendor_id", "Done by", "ref", ref="accounts", list=True),
            F("approved_by", "Approved by"), F("approved_on", "Approved on", "date"),
            F("parts", "Parts", "money"), F("labor", "Labor", "money"), F("completed", "Completed", "date"),
            F("repeat_months", "Repeat every (months)", "int", help="Finishing the job adds the next one"), F("notes", "Notes", "long"),
        ], title="title", sort="IFNULL(due,'9999'), id DESC", after_save=after_work,
            board=dict(field="status", cards=["trailer_id", "kind", "priority", "due", "vendor_id"], hide_old="completed")),
    ],
    settings=[
        dict(key="reg_warn_days", label="Days' warning before registration or insurance expires", type="int", default=60),
        dict(key="tire_watch", label="Watch tires from this age (years)", type="num", default=5.0),
        dict(key="tire_replace", label="Tires are too old from this age (years)", type="num", default=6.0),
    ],
    nav=[
        dict(group="Trailer care", label="Care overview", page="p/care"),
        dict(group="Trailer care", label="Registration", page="p/registration"),
        dict(group="Trailer care", label="Tire dates", page="p/tires"),
        dict(group="Trailer care", label="Maintenance and repairs", page="b/work_orders"),
    ],
)
