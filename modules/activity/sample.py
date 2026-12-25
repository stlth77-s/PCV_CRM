"""Made-up camera reads, for showing how the system works before real Flock cameras are connected.

Only touches the made-up RVs, whose plates start with SMP. Everything added here is marked as a sample and can be removed in one click.
"""
import random
from datetime import datetime, timedelta

from core import db
from core.registry import Problem

TRUCKS = ["white", "gray", "black", "silver", "red", "blue"]


def remove(con):
    n = con.execute("DELETE FROM trailer_events WHERE sample=1 OR detail LIKE '%(sample read)'").rowcount
    con.execute("UPDATE trailer_events SET camera_id=NULL WHERE camera_id IN (SELECT id FROM cameras WHERE outside_id LIKE 'SAMPLE-%')")
    con.execute("DELETE FROM cameras WHERE outside_id LIKE 'SAMPLE-%'")
    return n


def load(con):
    rvs = db.rows(con, """SELECT t.*, l.code lot, l.name lot_name FROM trailers t JOIN spaces s ON s.id=t.space_id JOIN lots l ON l.id=s.lot_id
                          WHERE t.plate LIKE 'SMP%' AND t.status='Active' ORDER BY t.id""")
    if not rvs:
        raise Problem("There are no made-up RVs here to add reads for. Sample reads are never added to real RVs.")
    if db.setting(con, "camera_on"):
        raise Problem("Real camera reads are turned on, so samples can't be added.")
    remove(con)
    cams, names = {}, {}
    for l in db.rows(con, "SELECT id, code, name FROM lots ORDER BY sort"):
        for way, d in (("IN", "Arriving"), ("OUT", "Leaving")):
            nm = f"{l['name']} {'entrance' if way == 'IN' else 'exit'}"
            cams[l["code"], d] = db.insert(con, "cameras", dict(name=nm, outside_id=f"SAMPLE-{l['code']}-{way}", lot_id=l["id"], direction=d, status="Sample"))
            names[cams[l["code"], d]] = nm
    gate = db.insert(con, "cameras", dict(name="Resort entrance, Village Drive", outside_id="SAMPLE-RESORT", direction="Seen", status="Sample"))
    names[gate] = "Resort entrance, Village Drive"
    now = datetime.strptime(db.now(), "%Y-%m-%d %H:%M:%S")
    today = datetime.combine(db.today(), datetime.min.time())
    R, out = random.Random(1805), []

    def read(t, when, cam, kind, unplanned=0, reviewed=0, notes=None, detail=None):
        if when > now or when < today - timedelta(700):
            return
        rig = "" if t["kind"] == "Motorhome" else f", towed by a {R.choice(TRUCKS)} pickup"
        out.append((t["id"], str(when)[:19], "Camera", kind, detail or names[cam], cam, 1, unplanned, reviewed, notes, 1, round(R.uniform(88, 99.6), 1), f"{t['kind']}{rig}", db.now(), db.now()))

    def at(day, lo=8, hi=16):
        return day.replace(hour=0, minute=0, second=0) + timedelta(hours=R.randint(lo, hi), minutes=R.randint(0, 59), seconds=R.randint(0, 59))

    def trip(t, leave, back):
        """Out of the lot, past the resort gate, and home again."""
        a = at(leave)
        read(t, a, cams[t["lot"], "Leaving"], "Leaving")
        if leave > today - timedelta(150) and R.random() < .8:
            read(t, a + timedelta(minutes=R.randint(9, 28)), gate, "Seen")
        if back:
            b = at(back, 11, 17)
            if back > today - timedelta(150) and R.random() < .8:
                read(t, b - timedelta(minutes=R.randint(9, 28)), gate, "Seen")
            read(t, b, cams[t["lot"], "Arriving"], "Arriving")

    # The reads follow what the tow board already says about each RV
    board = {}
    for e in db.rows(con, "SELECT trailer_id, at, detail FROM trailer_events WHERE source='Tow board' AND counts=1 ORDER BY at"):
        board.setdefault(e["trailer_id"], []).append((datetime.strptime(e["at"][:10], "%Y-%m-%d"), e["detail"]))
    for t in rvs:
        ev, k = board.get(t["id"], []), 0
        while k < len(ev):
            day, what = ev[k]
            nxt = ev[k + 1] if k + 1 < len(ev) else None
            if what in ("Tow to resort", "Owner took out"):
                if nxt and nxt[1] in ("Tow to storage", "Owner returned"):
                    trip(t, day, nxt[0])
                    k += 1
                elif not nxt and t["location"] != "Storage":
                    trip(t, day, None)
                else:
                    trip(t, day, day + timedelta(R.randint(3, 9)))
            else:
                read(t, at(day, 11, 17), cams[t["lot"], "Arriving"], "Arriving")
            k += 1
    # Tows on the road right now
    by_id = {t["id"]: t for t in rvs}
    for m in db.rows(con, "SELECT trailer_id, kind FROM moves WHERE status='On the road' AND date=?", (db.today().isoformat(),)):
        if m["trailer_id"] in by_id:
            t = by_id[m["trailer_id"]]
            read(t, now - timedelta(minutes=R.randint(4, 40)), cams[t["lot"], "Leaving"], "Leaving")
    # The ones a manager should look at: movement nobody scheduled
    quiet = [t for t in rvs if t["location"] == "Storage" and len(board.get(t["id"], [])) and board[t["id"]][-1][0] < today - timedelta(20)]
    pick = lambda code: quiet.pop(next(i for i, t in enumerate(quiet) if t["lot"] == code))
    for code, back, hh, mm in (("FS", 1, 2, 17), ("AP", 2, 23, 41), ("SR", 4, 5, 52)):
        t = pick(code)
        read(t, today - timedelta(back) + timedelta(hours=hh, minutes=mm, seconds=R.randint(0, 59)), cams[code, "Leaving"], "Leaving", unplanned=1)
    t = pick("DL")
    d = today - timedelta(3)
    read(t, d + timedelta(hours=10, minutes=8), cams["DL", "Leaving"], "Leaving", unplanned=1, reviewed=1, notes="Owner picked it up. Called the office after.")
    read(t, d + timedelta(hours=16, minutes=33), cams["TS", "Arriving"], "Arriving", unplanned=1, detail=f"{names[cams['TS', 'Arriving']]}. Belongs at {t['lot_name']}.")
    for code, back, why in (("SD", 9, "Owner took it to a tire shop. Fine."), ("DO", 16, "Our own driver, tow wasn't entered."), ("TS", 27, "Owner's son, on the contact list.")):
        t = pick(code)
        d = today - timedelta(back)
        read(t, d + timedelta(hours=9, minutes=R.randint(0, 59)), cams[code, "Leaving"], "Leaving", unplanned=1, reviewed=1, notes=why)
        read(t, d + timedelta(hours=15, minutes=R.randint(0, 59)), cams[code, "Arriving"], "Arriving", unplanned=1, reviewed=1, notes=why)
    con.executemany("""INSERT INTO trailer_events(trailer_id,at,source,kind,detail,camera_id,counts,unplanned,reviewed,notes,sample,confidence,seen_as,created_at,updated_at)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", out)
    return dict(cameras=len(cams) + 1, reads=len(out))
