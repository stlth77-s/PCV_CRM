"""Storage lots, spaces, stored RVs, tows and the waiting list."""
from flask import g, jsonify, request

from core import db
from core.auth import need_write, staff_only
from core.registry import F, Problem, TABLES, table
from modules.contacts.module import add_role


def monthly_rate(con, length):
    over = max(0, (length or 0) - db.setting(con, "storage_base_ft"))
    return round(db.setting(con, "storage_base") + over * db.setting(con, "storage_per_ft"), 2)


def before_trailer(con, row, old):
    now = {**(old or {}), **row}
    if row.get("plate"):
        row["plate"] = "".join(c for c in row["plate"].upper() if c.isalnum())
    sp = now.get("space_id")
    if sp:
        other = db.one(con, "SELECT id, make, model FROM trailers WHERE space_id=? AND id<>?", (sp, old["id"] if old else 0))
        if other:
            raise Problem(f"That space already belongs to another RV ({other['make'] or ''} {other['model'] or ''}).")
        s = db.one(con, "SELECT * FROM spaces WHERE id=?", (sp,))
        if s["status"] != "Open" and sp != (old or {}).get("space_id"):
            raise Problem(f"Space {s['code']} is {s['status'].lower()}.")
        if s["length"] and now.get("length") and now["length"] > s["length"] and (sp, now["length"]) != ((old or {}).get("space_id"), (old or {}).get("length")):
            raise Problem(f"A {now['length']:g} ft RV won't fit space {s['code']} ({s['length']} ft).")
        if not old and now.get("location") == "Out":
            row["location"] = "Storage"
        if not now.get("stored_since"):
            row["stored_since"] = db.today().isoformat()
        if now.get("monthly") is None:
            row["monthly"] = monthly_rate(con, now.get("length"))
    if now.get("status") == "Left storage" and sp:
        row["space_id"] = None


def after_trailer(con, row, old, user):
    if row["space_id"]:
        add_role(con, row["account_id"], "Storage customer")


KINDS = {"Tow to resort": "Resort", "Tow to storage": "Storage", "Owner took out": "Out", "Owner returned": "Storage",
         "Move to another space": "Storage", "To repair shop": "Repair shop", "Back from repair shop": "Storage"}


def before_move(con, row, old):
    now = {**(old or {}), **row}
    if old and old["status"] == "Done" and row.get("status", "Done") != "Done":
        raise Problem("This move is finished. Enter a new move instead.")
    if now.get("kind") == "Move to another space" and now.get("status") == "Done" and not now.get("to_space_id"):
        raise Problem("Pick the new space first.")


def after_move(con, row, old, user):
    if row["status"] == "Done" and (not old or old["status"] != "Done"):
        from core.crud import save
        ch = {"location": KINDS[row["kind"]]}
        if row["to_space_id"]:
            ch["space_id"] = row["to_space_id"]
        save(con, "trailers", ch, row["trailer_id"], user, system=True)
        at = db.now() if row["date"] == db.today().isoformat() else f"{row['date']} 12:00:00"
        # Moving to another space keeps the lot tidy; it isn't the owner using the RV.
        db.insert(con, "trailer_events", dict(trailer_id=row["trailer_id"], at=at, source="Tow board", kind="Moved", detail=row["kind"],
                                              counts=0 if row["kind"] in ("Move to another space", "To repair shop", "Back from repair shop") else 1))


def register(bp):
    @bp.get("/api/yard")
    @staff_only
    def yards():
        with db.read() as con:
            return jsonify(rows=db.rows(con, """SELECT l.*, (SELECT COUNT(*) FROM spaces s WHERE s.lot_id=l.id) spaces,
                (SELECT COUNT(*) FROM trailers t JOIN spaces s ON s.id=t.space_id WHERE s.lot_id=l.id) taken,
                (SELECT COUNT(*) FROM trailers t JOIN spaces s ON s.id=t.space_id WHERE s.lot_id=l.id AND t.location<>'Storage') away,
                (SELECT COUNT(*) FROM spaces s WHERE s.lot_id=l.id AND s.status<>'Open') closed FROM lots l ORDER BY l.sort, l.name"""),
                waiting=db.val(con, "SELECT COUNT(*) FROM storage_waitlist WHERE status='Waiting'"))

    @bp.get("/api/yard/<int:lid>")
    @staff_only
    def yard(lid):
        from modules.care.module import overview
        with db.read() as con:
            care = {c["id"]: c for c in overview(con, "care" not in g.disabled, "activity" not in g.disabled)}
            sp = db.rows(con, """SELECT s.id, s.code, s.row_name, s.length, s.status, t.id AS trailer_id FROM spaces s LEFT JOIN trailers t ON t.space_id=s.id
                                 WHERE s.lot_id=? ORDER BY s.row_name, s.sort""", (lid,))
            for s in sp:
                s["rv"] = care.get(s["trailer_id"])
            return jsonify(spaces=sp)

    @bp.post("/api/lots/<int:lid>/spaces")
    @staff_only
    def add_spaces(lid):
        """Lay out a block of spaces at once: rows A to J, 25 each."""
        need_write("storage")
        j = request.json
        rows_, per = [r.strip().upper() for r in j.get("rows", "").split(",") if r.strip()], int(j.get("per_row") or 0)
        if not rows_ or not 1 <= per <= 200 or len(rows_) > 60:
            raise Problem("Enter row names separated by commas and 1 to 200 spaces per row.")
        with db.write() as con:
            lot = db.one(con, "SELECT * FROM lots WHERE id=?", (lid,))
            if not lot:
                raise Problem("That lot no longer exists.", 404)
            n = make_spaces(con, lot, rows_, per, int(j.get("length") or 0) or None)
            db.log(con, g.user["username"], "added spaces", "lots", lid, {"count": n})
        return jsonify(count=n)

    @bp.get("/api/storage/rate")
    @staff_only
    def rate():
        with db.read() as con:
            return jsonify(monthly=monthly_rate(con, request.args.get("length", 0, float)))


def make_spaces(con, lot, row_names, per, length):
    n, have = 0, {r["code"] for r in con.execute("SELECT code FROM spaces")}
    for r in row_names:
        for i in range(1, per + 1):
            code = f"{lot['code']}-{r}{i:02d}"
            if code not in have:
                db.insert(con, "spaces", dict(lot_id=lot["id"], code=code, row_name=r, sort=i, length=length, status="Open"))
                n += 1
    return n


MODULE = dict(
    key="storage", label="RV storage", order=50, requires=["contacts"], write=["Front desk", "Storage yard"], js=True, global_search=["trailers", "spaces"],
    tables=[
        table("lots", "Storage lot", "Storage lots", [
            F("name", "Name", required=True, list=True), F("code", "Short code", required=True, list=True, help="Starts every space number, like SD-A01"),
            F("address", "Address", list=True), F("acres", "Acres", "num"), F("rated", "Rated capacity", "int", list=True),
            F("owned", "Property", "select", options=["Owned", "Leased"], default="Owned", list=True), F("gate", "Gate and access notes"),
            F("sort", "Order", "int", default=0), F("notes", "Notes", "long"),
        ], key="code", sort="sort, name"),
        table("spaces", "Storage space", "Storage spaces", [
            F("code", "Space", required=True, list=True), F("lot_id", "Lot", "ref", ref="lots", required=True, list=True),
            F("row_name", "Row", list=True), F("sort", "Position", "int"), F("length", "Longest RV (ft)", "int", list=True),
            F("status", "Status", "select", options=["Open", "Closed", "Reserved"], default="Open", list=True), F("notes", "Notes"),
        ], title="code", key="code", sort="code", search=["code"]),
        table("trailers", "RV", "RVs and trailers", [
            F("account_id", "Owner", "ref", ref="accounts", required=True, list=True),
            F("kind", "Type", "select", options=["Travel trailer", "Fifth wheel", "Toy hauler", "Motorhome", "Tent trailer", "Boat trailer", "Other"], default="Travel trailer", list=True),
            F("year", "Year", "int", list=True), F("make", "Make", required=True, list=True), F("model", "Model", list=True),
            F("length", "Length (ft)", "num", list=True), F("slides", "Slide-outs", "select", options=["None", "Driver side", "Passenger side", "Both sides"], help="As you sit in the driver's seat"), F("color", "Color"), F("vin", "VIN"),
            F("status", "Status", "select", options=["Active", "Left storage", "Sold"], default="Active", list=True),
            F("space_id", "Storage space", "ref", ref="spaces", list=True, section="Storage"),
            F("location", "Where it is now", "select", options=["Storage", "Resort", "Out", "Repair shop"], default="Out", list=True),
            F("stored_since", "Stored since", "date"), F("monthly", "Monthly rate", "money", help="Leave blank to work it out from the length"),
            F("paid_through", "Paid through", "date", list=True), F("key_tag", "Key tag"),
            F("hitch", "Hitch and tow notes"), F("setup_notes", "Set-up notes for deliveries", "long"),
            F("plate", "License plate", list=True, section="Registration and insurance"), F("reg_state", "State", default="CA"),
            F("reg_expires", "Registration expires", "date", list=True), F("non_op", "Filed non-operational (PNO)", "bool"),
            F("reg_sent", "Owner sent current registration", "date"),
            F("insurer", "Insurance company"), F("ins_expires", "Insurance expires", "date"),
            F("idle_ok", "Long stay is agreed until", "date", section="Activity", help="Stops the sitting-too-long alert until this date"),
            F("notes", "Notes", "long"),
        ], title="IFNULL(year||' ','') || make || IFNULL(' '||model,'') || IFNULL(' · '||plate,'')", key="plate", sort="make, model",
            before_save=before_trailer, after_save=after_trailer, search=["make", "model", "plate", "vin", "year"]),
        table("moves", "Move", "Tows and moves", [
            F("trailer_id", "RV", "ref", ref="trailers", required=True, list=True),
            F("kind", "Move", "select", options=list(KINDS), default="Tow to resort", required=True, list=True),
            F("date", "Date", "date", required=True, list=True), F("time", "Time", list=True),
            F("status", "Status", "select", options=["Requested", "Scheduled", "On the road", "Done", "Cancelled"], default="Requested", list=True),
            F("driver", "Driver", list=True), F("site_id", "Resort site", "ref", ref="sites", list=True),
            F("to_space_id", "New storage space", "ref", ref="spaces"), F("reservation_id", "Reservation", "ref", ref="reservations"),
            F("fee", "Fee", "money"), F("condition", "Condition noted", "long", help="Tires, damage, slide-outs, anything seen on the way"),
            F("notes", "Notes", "long"),
        ], title="kind || ' ' || date", sort="date, time", before_save=before_move, after_save=after_move,
            board=dict(field="status", cards=["trailer_id", "kind", "date", "time", "driver", "site_id"], hide_old="date")),
        table("storage_waitlist", "Waiting list entry", "Storage waiting list", [
            F("account_id", "Account", "ref", ref="accounts", required=True, list=True), F("added", "Added", "date", required=True, list=True, default=lambda: db.today().isoformat()),
            F("length", "RV length (ft)", "num", list=True), F("kind", "RV type", list=True),
            F("status", "Status", "select", options=["Waiting", "Offered", "Placed", "Declined"], default="Waiting", list=True), F("notes", "Notes", "long"),
        ], title="'Waiting since ' || added", sort="status<>'Waiting', added, id"),
    ],
    settings=[
        dict(key="storage_base", label="Monthly storage, base", type="money", default=66.0, help="From November 1, 2026"),
        dict(key="storage_base_ft", label="Feet included in the base", type="int", default=28),
        dict(key="storage_per_ft", label="Added per foot over that", type="money", default=1.65, help="Worked back from the 42 ft price; check it against the rate card"),
        dict(key="tow_fee", label="Fee for each tow", type="money", default=0.0, help="Enter the current tow fee"),
    ],
    nav=[
        dict(group="RV storage", label="Storage lots", page="p/yards"),
        dict(group="RV storage", label="RVs and trailers", page="t/trailers"),
        dict(group="RV storage", label="Tow board", page="b/moves"),
        dict(group="RV storage", label="Waiting list", page="t/storage_waitlist"),
    ],
)
