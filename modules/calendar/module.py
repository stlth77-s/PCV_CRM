"""The prime / non-prime calendar: build a year from rules, adjust single nights, publish it, print it."""
from datetime import date, timedelta

from flask import g, jsonify, request

from core import db
from core.auth import need_manager, need_write, staff_only
from core.registry import Problem


def nth_weekday(y, m, wd, n):
    """n-th weekday of a month (Monday=0); n=-1 is the last."""
    if n > 0:
        d = date(y, m, 1)
        return d + timedelta((wd - d.weekday()) % 7 + 7 * (n - 1))
    d = date(y + (m == 12), m % 12 + 1, 1) - timedelta(1)
    return d - timedelta((d.weekday() - wd) % 7)


def build_year(y):
    """The resort's usual pattern as nights: {date: (class, label, minimum nights)}"""
    out = {}

    def put(a, b, label, cls="Prime", mn=None):
        while a <= b:
            if a.year == y:
                old = out.get(a)
                out[a] = (cls, label, mn or (old[2] if old else None))
            a += timedelta(1)

    memorial, labor = nth_weekday(y, 5, 0, -1), nth_weekday(y, 9, 0, 1)
    thanks = nth_weekday(y, 11, 3, 4)
    d = date(y, 9, 1)
    while d.month in (9, 10):
        if d.weekday() in (4, 5):
            put(d, d, "Prime weekend")
        d += timedelta(1)
    put(memorial + timedelta(4), date(y, 8, 31), "Summer")
    put(memorial - timedelta(3), memorial - timedelta(1), "Memorial Day", mn=3)
    put(labor - timedelta(3), labor - timedelta(1), "Labor Day", mn=3)
    put(thanks - timedelta(6), thanks + timedelta(4), "Thanksgiving")
    put(thanks - timedelta(1), thanks + timedelta(2), "Thanksgiving", mn=4)
    put(date(y, 12, 26), date(y, 12, 31), "Christmas")
    put(date(y, 1, 1), date(y, 1, 1), "Christmas")
    # Three-night holidays apply when the day falls Friday to Monday.
    for h, label in ((date(y, 7, 4), "Independence Day"), (date(y, 11, 11), "Veterans Day"), (date(y, 1, 1), "New Year's Day"),
                     (nth_weekday(y, 2, 0, 3), "Presidents' Day")):
        if h.weekday() in (4, 5, 6, 0):
            fri = h - timedelta((h.weekday() - 4) % 7)
            for i in range(3):
                n = fri + timedelta(i)
                if n.year == y:
                    cls = out.get(n, ("Non-prime",))[0]
                    out[n] = (cls, label, 3)
    return out


def night_info(con, a, b):
    """{iso night: {cls, label, min_nights}} for a <= night < b. Nights with no entry are non-prime."""
    return {r["night"]: r for r in db.rows(con, "SELECT night, cls, label, min_nights FROM calendar_nights WHERE night>=? AND night<?", (str(a), str(b)))}


def published(con, year):
    return db.val(con, "SELECT status FROM calendar_years WHERE year=?", (year,)) == "Published"


def fill(con, y):
    con.execute("DELETE FROM calendar_nights WHERE night LIKE ?", (f"{y}-%",))
    for d, (cls, label, mn) in build_year(y).items():
        con.execute("INSERT INTO calendar_nights(night,cls,label,min_nights) VALUES(?,?,?,?)", (d.isoformat(), cls, label, mn))
    con.execute("INSERT INTO calendar_years(year,status) VALUES(?,'Draft') ON CONFLICT(year) DO UPDATE SET status='Draft'", (y,))


def migrate(con):
    con.execute("CREATE TABLE IF NOT EXISTS calendar_nights (night TEXT PRIMARY KEY, cls TEXT NOT NULL, label TEXT, min_nights INTEGER)")
    con.execute("CREATE TABLE IF NOT EXISTS calendar_years (year INTEGER PRIMARY KEY, status TEXT, note TEXT)")


def register(bp):
    @bp.get("/api/calendar/<int:y>")
    @staff_only
    def get_year(y):
        with db.read() as con:
            return jsonify(year=y, status=db.val(con, "SELECT status FROM calendar_years WHERE year=?", (y,)) or "Not made",
                           nights=night_info(con, date(y, 1, 1), date(y + 1, 1, 1)),
                           booked=dict(con.execute("SELECT night, COUNT(*) FROM reservation_nights WHERE night LIKE ? GROUP BY night", (f"{y}-%",)).fetchall()))

    def reclass(con, nights):
        """Booked nights follow the calendar, so free-night counts stay right. Prices already agreed don't change."""
        info = night_info(con, min(nights), date.fromisoformat(max(nights)) + timedelta(1))
        for n in nights:
            con.execute("UPDATE reservation_nights SET cls=? WHERE night=?", ((info.get(n) or {}).get("cls", "Non-prime"), n))

    @bp.post("/api/calendar/<int:y>/build")
    @staff_only
    def build(y):
        need_write("calendar")
        if not 2020 <= y <= 2060:
            raise Problem("Pick a year between 2020 and 2060.")
        with db.write() as con:
            if published(con, y):
                raise Problem("This year is published. Unpublish it before rebuilding.")
            fill(con, y)
            reclass(con, [(date(y, 1, 1) + timedelta(i)).isoformat() for i in range((date(y + 1, 1, 1) - date(y, 1, 1)).days)])
            db.log(con, g.user["username"], "built calendar", "calendar", y)
        return jsonify(ok=True)

    @bp.post("/api/calendar/<int:y>/paint")
    @staff_only
    def paint(y):
        need_write("calendar")
        j = request.json
        nights = sorted({date.fromisoformat(n).isoformat() for n in j["nights"]})
        if j["cls"] not in ("Prime", "Non-prime") or not nights or any(not n.startswith(str(y)) for n in nights):
            raise Problem("Pick at least one night and a type.")
        mn = int(j["min_nights"]) if j.get("min_nights") else None
        with db.write() as con:
            if published(con, y):
                need_manager()
            for n in nights:
                con.execute("INSERT OR REPLACE INTO calendar_nights(night,cls,label,min_nights) VALUES(?,?,?,?)", (n, j["cls"], j.get("label") or None, mn))
            con.execute("INSERT OR IGNORE INTO calendar_years(year,status) VALUES(?,'Draft')", (y,))
            reclass(con, nights)
            db.log(con, g.user["username"], "changed calendar", "calendar", y, {"nights": nights, "to": j["cls"], "label": j.get("label")})
        return jsonify(ok=True)

    @bp.post("/api/calendar/<int:y>/status")
    @staff_only
    def status(y):
        need_manager()
        s = "Published" if request.json.get("publish") else "Draft"
        with db.write() as con:
            if not db.val(con, "SELECT 1 FROM calendar_years WHERE year=?", (y,)):
                raise Problem("Build the calendar first.")
            con.execute("UPDATE calendar_years SET status=? WHERE year=?", (s, y))
            db.log(con, g.user["username"], s.lower() + " calendar", "calendar", y)
        return jsonify(ok=True)


MODULE = dict(key="calendar", label="Prime calendar", order=30, write=[], js=True, migrate=migrate,
              nav=[dict(group="Reservations", label="Prime calendar", page="p/calendar")])
