"""Maintenance for campsites and storage lots, and the site rules that come out of it.

A problem is logged on a site or lot and worked on the board. If it can't be corrected, a manager turns it into a site rule,
and the booking screens (front desk and online) then keep the wrong RVs off that site.
"""
from datetime import date

from flask import g, has_app_context, jsonify, request

from core import auth, db
from core.registry import F, Problem, table

RV_TYPES = ["Travel trailer", "Fifth wheel", "Toy hauler", "Motorhome", "Tent trailer", "Boat trailer", "Other"]
PULLED = {"Travel trailer", "Fifth wheel", "Toy hauler", "Tent trailer", "Boat trailer"}
SLIDES = ["None", "Driver side", "Passenger side", "Both sides"]
PROBLEMS = ["Tree or branch in the way", "Too tight to back in", "Too narrow for slide-outs", "Broken sprinkler", "Power pedestal", "Water hookup", "Sewer hookup",
            "Pad not level", "Road or gravel", "Drainage", "Fence or gate", "Lighting", "Camera", "Weeds and trimming", "Trash", "Pests", "Other"]
STEPS = ["Reported", "Scheduled", "In progress", "Waiting for parts", "Can't be fixed", "Site rule added", "Done", "Cancelled"]
OVER = ("Site rule added", "Done", "Cancelled")
KINDS = ["Longest RV", "Shortest RV", "No slide-outs", "Not for these RVs", "Note"]

LENGTHS = ["24 ft", "28 ft", "30 ft", "35 ft", "40 ft", "42 ft or more"]
BLOCK = ("block_ft", "block_sites", "block_skip")


# ---------- which sites a rule covers
def numbers(text):
    """'1-20, 45' as a set of site numbers."""
    out = set()
    for part in (text or "").replace(";", ",").replace("\u2013", "-").replace(" to ", "-").split(","):
        part = "".join(part.split())
        a, dash, b = part.partition("-")
        if dash and a.isdigit() and b.isdigit():
            if int(b) < int(a) or int(b) - int(a) > 5000:
                raise Problem(f"Check the site numbers: {part}.")
            out |= {str(n) for n in range(int(a), int(b) + 1)}
        elif dash:
            raise Problem(f"Check the site numbers: {part}. Write them like 1-20, 45.")
        elif part:
            out.add(part)
    return out


def size(site):
    return "42 ft or more" if site["longer_ok"] or (site["max_length"] or 0) >= 42 else f"{site['max_length'] or 0:g} ft"


def covered(rule, sites):
    """The sites a rule is for. Worked out each time, so a site whose length is changed later moves in or out by itself."""
    if rule["site_id"]:
        return [s for s in sites if s["id"] == rule["site_id"]]
    ft, only, skip = {x for x in (rule["block_ft"] or "").split(", ") if x}, numbers(rule["block_sites"]), numbers(rule["block_skip"])
    if not (ft or only):
        return []
    return [s for s in sites if (not ft or size(s) in ft) and (not only or s["number"] in only) and s["number"] not in skip]


def covers(rule, con):
    if rule["site_id"]:
        return f"Site {db.val(con, 'SELECT number FROM sites WHERE id=?', (rule['site_id'],))}"
    ft, only = (rule["block_ft"] or "").replace(", ", " and "), (rule["block_sites"] or "").strip()
    text = f"All {ft} sites" + (f" in {only}" if only else "") if ft else f"Sites {only}"
    return text + (f", except {rule['block_skip'].strip()}" if (rule["block_skip"] or "").strip() else "")


def all_sites(con):
    return db.rows(con, "SELECT id, number, max_length, longer_ok FROM sites ORDER BY CAST(number AS INTEGER), number")


# ---------- rules
def who(rule):
    t = [x for x in (rule["rv_types"] or "").split(", ") if x]
    if not t:
        return "RVs"
    return " or ".join({"Any pull trailer": "pull trailers"}.get(x, x.lower() + "s" if x != "Other" else "other RVs") for x in t)


def describe(rule):
    r = rule["rule"]
    side = {"Driver side": " on the driver side", "Passenger side": " on the passenger side"}.get(rule["slide_side"], "")
    if r == "Longest RV":
        return f"No {who(rule)} over {rule['max_ft']:g} ft"
    if r == "Shortest RV":
        return f"No {who(rule)} under {rule['min_ft']:g} ft"
    if r == "No slide-outs":
        return f"No slide-outs{side}" + (f" for {who(rule)}" if rule["rv_types"] else "")
    if r == "Not for these RVs":
        return f"No {who(rule)}"
    return rule["reason"] or "Note"


def verdict(rule, rv):
    """True: this RV breaks the rule. False: it's fine. None: can't tell without knowing more about the RV."""
    if rule["rule"] == "Note":
        return False
    types = {x for x in (rule["rv_types"] or "").split(", ") if x}
    if "Any pull trailer" in types:
        types |= PULLED
    fits = True if not types else None if not rv.get("kind") else rv["kind"] in types
    if fits is False:
        return False
    if rule["rule"] in ("Longest RV", "Shortest RV"):
        if not rv.get("length"):
            return None
        return False if (rv["length"] <= rule["max_ft"] if rule["rule"] == "Longest RV" else rv["length"] >= rule["min_ft"]) else fits
    if rule["rule"] == "No slide-outs":
        s = rv.get("slides")
        if s == "None":
            return False
        bad = None if not s else rule["slide_side"] in (None, "Either side") or s in (rule["slide_side"], "Both sides")
        return False if bad is False else (True if bad and fits else None)
    return fits


def on():
    return not (has_app_context() and "grounds" in g.get("disabled", ()))


def active_rules(con, site_id=None):
    """Every active rule by site id, with rules for a block of sites spread over the sites they cover."""
    out = {}
    if on():
        sites = [s for s in all_sites(con) if not site_id or s["id"] == site_id]
        for r in db.rows(con, "SELECT * FROM site_rules WHERE status='Active'"):
            for s in covered(r, sites):
                out.setdefault(s["id"], []).append(r)
    return out


def check(con, site, rv, online=False, rules=None):
    """(rules broken, things to know) for one RV on one site. Online, not knowing counts as breaking: nobody is there to ask."""
    broken, notes = [], []
    if not on():
        return broken, notes
    for r in rules if rules is not None else active_rules(con, site["id"]).get(site["id"], []):
        text = describe(r)
        why = f" {r['reason'].rstrip('.')}." if r["reason"] and r["rule"] != "Note" and (r["show_guests"] or not online) else ""
        v = verdict(r, rv)
        if r["effect"] == "Block the booking" and (v is True or (v is None and online)):
            broken.append(f"Site {site['number']}: {text[0].lower() + text[1:]}.{why}")
        elif r["rule"] == "Note" or v is not False:
            if not online or r["show_guests"]:
                notes.append(f"{text.rstrip('.')}.{why}" + (" Ask about this RV before booking." if v is None and not online else ""))
    if not online:
        for j in db.rows(con, f"SELECT title, limit_ft FROM grounds_jobs WHERE site_id=? AND status NOT IN ({','.join('?' * len(OVER))})", (site["id"], *OVER)):
            notes.append(f"Open problem: {j['title']}" + (f" (RVs over {j['limit_ft']:g} ft)" if j["limit_ft"] else "") + ".")
    return broken, notes


def screen_sites(con, sites, rv, online):
    """Mark each open site that this RV shouldn't use."""
    rules = active_rules(con)
    for s in sites:
        s["broken"] = check(con, s, rv, online, rules[s["id"]])[0] if s["id"] in rules else []
        s["notes"] = [describe(r) for r in rules.get(s["id"], []) if r["show_guests"] or not online]
    return sites


def before_rule(con, row, old):
    if has_app_context() and g.get("user") and not auth.is_manager():
        raise Problem("Only a manager can change site rules, because they affect bookings. Mark the problem \"Can't be fixed\" and a manager will see it.", 403)
    now = {**{k: None for k in ("rv_types", "max_ft", "min_ft", "slide_side", "reason", "site_id", *BLOCK)}, **(old or {}), **row}
    if now["rule"] == "Shortest RV" and not (now["min_ft"] and now["min_ft"] > 0):
        raise Problem("Enter the shortest length allowed.")
    block = any((now[k] or "").strip() for k in BLOCK)
    if now["site_id"] and block:
        raise Problem("Pick one site or a block of sites, not both.")
    if not now["site_id"]:
        sites = all_sites(con)
        gone = (numbers(now["block_sites"]) | numbers(now["block_skip"])) - {s["number"] for s in sites}
        if gone:
            few = sorted(gone, key=lambda n: (len(n), n))[:5]
            raise Problem(f"There's no site {', '.join(few)}{' and more' if len(gone) > 5 else ''}.")
        if not covered(now, sites):
            raise Problem("No site matches that. Check the lengths and site numbers." if now["block_ft"] or now["block_sites"] else "Pick the site, or choose a block of sites by length or number.")
    if now["rule"] == "Longest RV" and not (now["max_ft"] and now["max_ft"] > 0):
        raise Problem("Enter the longest length allowed.")
    if now["rule"] == "Not for these RVs" and not now["rv_types"]:
        raise Problem("Pick which RVs can't use the site.")
    if now["rule"] == "Note" and not now["reason"]:
        raise Problem("Write the note under Reason.")
    row["summary"], row["covers"] = describe(now), covers(now, con)


def after_rule(con, row, old, user):
    if not old and row["job_id"]:
        db.update(con, "grounds_jobs", row["job_id"], {"status": "Site rule added", "completed": db.today().isoformat()})
        reopen(con, db.one(con, "SELECT * FROM grounds_jobs WHERE id=?", (row["job_id"],)), user)
        db.log(con, user, "turned into a site rule", "grounds_jobs", row["job_id"], {"rule": row["summary"]})


# ---------- jobs
def before_job(con, row, old):
    now = {**{k: None for k in ("site_id", "lot_id", "space_id", "spot", "title")}, **(old or {}), **row}
    if row.get("space_id"):
        row["lot_id"] = db.val(con, "SELECT lot_id FROM spaces WHERE id=?", (row["space_id"],))
    if not (now["site_id"] or now["lot_id"] or now["space_id"] or now["spot"]):
        raise Problem("Pick the site or storage lot, or say where it is.")
    if now["site_id"] and (now["lot_id"] or now["space_id"]):
        raise Problem("Pick either a site or a storage lot, not both.")
    if not now["title"]:
        row["title"] = now["kind"]
    if not old and not row.get("reported_on"):
        row["reported_on"] = db.today().isoformat()
    if not old and not row.get("reported_by") and has_app_context() and g.get("user"):
        row["reported_by"] = g.user["name"] or g.user["username"]


def place(job):
    """The site or space that a job can close: (table, id, word used when closed)."""
    return ("sites", job["site_id"], "Closed for repair") if job["site_id"] else ("spaces", job["space_id"], "Closed") if job["space_id"] else None


def reopen(con, job, user):
    p = place(job)
    if not p or not job["closes"]:
        return
    col = "site_id" if p[0] == "sites" else "space_id"
    others = db.val(con, f"SELECT 1 FROM grounds_jobs WHERE {col}=? AND id<>? AND closes=1 AND status NOT IN ({','.join('?' * len(OVER))})", (p[1], job["id"], *OVER))
    if not others and db.val(con, f"SELECT status FROM {p[0]} WHERE id=?", (p[1],)) == p[2]:
        db.update(con, p[0], p[1], {"status": "Open"})
        db.log(con, user, "reopened", p[0], p[1], {"job": job["id"]})


def after_job(con, row, old, user):
    p, live = place(row), row["status"] not in OVER
    if old and old["closes"] and (not row["closes"] or not live or place(old) != p):
        reopen(con, old, user)
    if p and row["closes"] and live and db.val(con, f"SELECT status FROM {p[0]} WHERE id=?", (p[1],)) == "Open":
        db.update(con, p[0], p[1], {"status": p[2]})
        db.log(con, user, "closed for repair", p[0], p[1], {"job": row["id"]})
    if row["status"] == "Done" and (not old or old["status"] != "Done"):
        if not row["completed"]:
            db.update(con, "grounds_jobs", row["id"], {"completed": db.today().isoformat()})
        if row["repeat_months"]:
            d = date.fromisoformat(row["completed"] or db.today().isoformat())
            m = d.year * 12 + d.month - 1 + row["repeat_months"]
            db.insert(con, "grounds_jobs", {k: row[k] for k in ("site_id", "lot_id", "space_id", "spot", "kind", "title", "priority", "vendor_id", "repeat_months")}
                      | dict(status="Reported", due=date(m // 12, m % 12 + 1, min(d.day, 28)).isoformat(), reported_on=db.today().isoformat(), reported_by="Repeats"))


def sample(con):
    """Made-up problems and rules, for the made-up database."""
    S = lambda n: db.val(con, "SELECT id FROM sites WHERE number=?", (str(n),))
    L = lambda c: db.val(con, "SELECT id FROM lots WHERE code=?", (c,))
    from datetime import timedelta
    D = lambda n: (db.today() + timedelta(n)).isoformat()
    base = dict(priority="Normal", status="Reported", reported_by="Sample staff")
    for j in (dict(site_id=S(38), kind="Tree or branch in the way", title="Low branch hits the roof backing in", priority="Soon", due=D(4)),
              dict(site_id=S(135), kind="Too tight to back in", title="Post and tree, long trailers can't make the turn", limit_ft=30, status="Can't be fixed", details="Three tries last month. Motorhomes are fine."),
              dict(site_id=S(62), kind="Broken sprinkler", title="Sprinkler head sheared off, floods the pad", priority="Soon", status="Scheduled", due=D(1)),
              dict(site_id=S(216), kind="Power pedestal", title="50 amp breaker trips, smells hot", priority="Unsafe", status="Waiting for parts", closes=1, due=D(3)),
              dict(site_id=S(296), kind="Too narrow for slide-outs", title="Slide hits the neighbor's awning post", status="Can't be fixed"),
              dict(site_id=S(174), kind="Pad not level", title="Back left corner sinking", status="In progress", due=D(6)),
              dict(site_id=S(88), kind="Water hookup", title="Slow drip at the spigot", due=D(-3)),
              dict(site_id=S(351), kind="Sewer hookup", title="Cap missing", due=D(2)),
              dict(lot_id=L("AP"), kind="Fence or gate", title="Exit gate sticks half open", priority="Soon", status="Scheduled", due=D(1), spot="Exit gate"),
              dict(lot_id=L("SD"), kind="Lighting", title="Two pole lights out on the back row", due=D(5), spot="Rows N to P"),
              dict(lot_id=L("FS"), kind="Drainage", title="Row C puddles after rain", status="In progress", spot="Row C"),
              dict(lot_id=L("DL"), kind="Weeds and trimming", title="Weed control", due=D(12), repeat_months=3),
              dict(lot_id=L("SR"), kind="Road or gravel", title="Potholes at the entrance", spot="Entrance"),
              dict(spot="Restroom 2", kind="Water hookup", title="Outside spigot leaks", due=D(2)),
              dict(site_id=S(301), kind="Broken sprinkler", title="Stuck on overnight", status="Done", completed=D(-2), parts=18.5, labor=45)):
        jid = db.insert(con, "grounds_jobs", {**base, "reported_on": D(-6), **j})
        after_job(con, db.one(con, "SELECT * FROM grounds_jobs WHERE id=?", (jid,)), None, "sample")
    for r in (dict(site_id=S(136), rule="Longest RV", rv_types="Any pull trailer", max_ft=28, reason="Tight turn between two trees"),
              dict(site_id=S(150), rule="Longest RV", rv_types="Fifth wheel, Toy hauler", max_ft=30, reason="Sharp corner at Ocean View"),
              dict(site_id=S(297), rule="No slide-outs", slide_side="Driver side", reason="Power pedestal is too close"),
              dict(site_id=S(298), rule="No slide-outs", slide_side="Either side", reason="Narrow site"),
              dict(site_id=S(350), rule="Not for these RVs", rv_types="Fifth wheel, Toy hauler, Motorhome", reason="Curved site on the corner"),
              dict(site_id=S(174), rule="Note", reason="Back in from the ocean side"),
              dict(site_id=S(5), rule="Note", reason="Low branches along the creek"),
              dict(rule="Shortest RV", block_ft="42 ft or more", min_ft=30, reason="Keeps the longest sites for long RVs")):
        r = {**dict(site_id=None, block_ft=None, block_sites=None, block_skip=None, rv_types=None, max_ft=None, min_ft=None, slide_side=None, effect="Block the booking", show_guests=1, status="Active"), **r}
        db.insert(con, "site_rules", {**r, "summary": describe(r), "covers": covers(r, con)})


def migrate(con):
    for r in db.rows(con, "SELECT * FROM site_rules WHERE covers IS NULL"):
        db.update(con, "site_rules", r["id"], {"covers": covers(r, con)})


def register(bp):
    @bp.get("/api/grounds/rules")
    @auth.staff_only
    def rule_sites():
        """Active rules with the sites each one covers."""
        with db.read() as con:
            sites = all_sites(con)
            return jsonify(rows=[{**r, "sites": [s["id"] for s in covered(r, sites)]} for r in db.rows(con, "SELECT * FROM site_rules WHERE status='Active' ORDER BY id")])

    @bp.get("/api/grounds/conflicts")
    @auth.staff_only
    def conflicts():
        """Stays already booked that a site rule or a closed site gets in the way of."""
        """?rule_id= looks at one rule only."""
        out, rules, only = [], active_rules(con := db.connect()), request.args.get("rule_id", 0, int)
        try:
            for r in db.rows(con, """SELECT r.id, r.conf_no, r.arrive, r.depart, r.site_id, r.rv_length, r.rv_kind, r.rv_slides, a.name, a.phone, s.number, s.status site_status,
                    t.kind t_kind, t.slides t_slides, t.length t_length FROM reservations r JOIN sites s ON s.id=r.site_id JOIN accounts a ON a.id=r.account_id LEFT JOIN trailers t ON t.id=r.trailer_id
                    WHERE r.status IN ('Pending','Confirmed','Checked in') AND r.depart>? ORDER BY r.arrive""", (db.today().isoformat(),)):
                if request.args.get("site_id", 0, int) not in (0, r["site_id"]):
                    continue
                rv = dict(kind=r["rv_kind"] or r["t_kind"], slides=r["rv_slides"] or r["t_slides"], length=r["rv_length"] or r["t_length"])
                why = check(con, dict(id=r["site_id"], number=r["number"]), rv, False, [x for x in rules.get(r["site_id"], []) if only in (0, x["id"])])[0]
                if r["site_status"] != "Open" and not only:
                    why = [f"Site {r['number']} is {r['site_status'].lower()}."] + why
                if why:
                    out.append({**{k: r[k] for k in ("id", "conf_no", "arrive", "depart", "name", "phone", "number")}, "why": why})
        finally:
            con.close()
        return jsonify(rows=out)

    @bp.post("/api/grounds/sample")
    @auth.staff_only
    def add_sample():
        auth.need_admin()
        with db.write() as con:
            if not db.val(con, "SELECT 1 FROM trailers WHERE plate LIKE 'SMP%'") or db.val(con, "SELECT 1 FROM grounds_jobs"):
                raise Problem("Sample problems only go into the made-up database, before any real ones are entered.")
            sample(con)
        return jsonify(ok=True)


MODULE = dict(
    key="grounds", label="Site and lot maintenance", order=55, requires=["reservations", "storage"], write=["Front desk", "Storage yard"], js=True, migrate=migrate,
    tables=[
        table("grounds_jobs", "Site or lot problem", "Site and lot maintenance", [
            F("site_id", "Site", "ref", ref="sites", list=True), F("lot_id", "Storage lot", "ref", ref="lots", list=True),
            F("space_id", "Storage space", "ref", ref="spaces", help="If it's one space in a lot"), F("spot", "Where exactly", list=True, help="Row C, exit gate, restroom 2"),
            F("kind", "Problem", "select", options=PROBLEMS, default="Other", required=True, list=True),
            F("title", "What's wrong", list=True, help="Blank uses the problem type"),
            F("limit_ft", "Trouble for RVs over (ft)", "num", help="For tight sites"),
            F("priority", "Priority", "select", options=["Normal", "Soon", "Unsafe"], default="Normal", list=True),
            F("status", "Status", "select", options=STEPS, default="Reported", list=True),
            F("closes", "Keep the site or space closed until this is done", "bool"),
            F("due", "Due", "date", list=True), F("vendor_id", "Done by", "ref", ref="accounts", section="Work"),
            F("parts", "Parts", "money"), F("labor", "Labor", "money"), F("completed", "Completed", "date"),
            F("repeat_months", "Repeat every (months)", "int", help="Finishing the job adds the next one"),
            F("reported_by", "Reported by"), F("reported_on", "Reported on", "date"), F("details", "Details", "long"),
        ], title="title", sort="IFNULL(due,'9999'), id DESC", before_save=before_job, after_save=after_job, before_delete=lambda con, old: reopen(con, old, "deleted"),
            board=dict(field="status", cards=["site_id", "lot_id", "spot", "kind", "priority", "due", "vendor_id"], hide_old="completed")),
        table("site_rules", "Site rule", "Site rules", [
            F("covers", "Sites", readonly=True, list=True), F("summary", "Rule", readonly=True, list=True),
            F("site_id", "One site", "ref", ref="sites", help="Or leave blank and pick a block of sites"),
            F("block_ft", "Every site of this length", "multi", options=LENGTHS),
            F("block_sites", "These site numbers", help="Like 1-20, 45. With lengths ticked, both have to match."),
            F("block_skip", "Except these sites", help="Leaves sites out of the block"),
            F("rule", "Kind of rule", "select", options=KINDS, default="Longest RV", required=True),
            F("rv_types", "Applies to", "multi", options=["Any pull trailer"] + RV_TYPES, help="None ticked means every RV"),
            F("max_ft", "Longest allowed (ft)", "num", help="For a longest RV rule"),
            F("min_ft", "Shortest allowed (ft)", "num", help="For a shortest RV rule"),
            F("slide_side", "Slide-outs on", "select", options=["Either side", "Driver side", "Passenger side"], help="For a slide-out rule. Sides are as you sit in the driver's seat."),
            F("reason", "Reason", list=True), F("effect", "What it does", "select", options=["Block the booking", "Just tell staff"], default="Block the booking", list=True),
            F("show_guests", "Show the reason to guests online", "bool", default=1), F("status", "Status", "select", options=["Active", "Off"], default="Active", list=True),
            F("job_id", "Came from", "ref", ref="grounds_jobs"),
        ], title="summary", sort="site_id IS NOT NULL, site_id, id", before_save=before_rule, after_save=after_rule, before_delete=lambda con, old: before_rule(con, {}, old)),
    ],
    nav=[
        dict(group="Grounds", label="Sites and lots", page="p/grounds"),
        dict(group="Grounds", label="Maintenance board", page="b/grounds_jobs"),
        dict(group="Grounds", label="Site rules", page="t/site_rules"),
    ],
)
