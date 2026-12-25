"""What a new database starts with. basics() is real set-up; sample() is made-up people for trying it out."""
import random
from datetime import date, timedelta

from core import db
from modules.calendar.module import fill
from modules.reservations.site_sizes import SIZES
from modules.storage.module import make_spaces, monthly_rate

# Storage yards and unit counts as listed in the company's fiscal 2026 annual report.
LOTS = [("Arriba Place", "AP", "2180 Arriba Place, Arroyo Grande", 19.3, 900, "Owned"), ("Sand Dollar", "SD", "1295 Sand Dollar Avenue, Oceano", 5.5, 400, "Owned"),
        ("Sheridan Road", "SR", "974 Sheridan Road, Arroyo Grande", 6.4, 200, "Owned"), ("Front Street", "FS", "2030 Front Street, Oceano", 2.2, 200, "Owned"),
        ("Delta Lane", "DL", "1909 Delta Lane, Oceano", 6.3, 200, "Leased"), ("22nd Street", "TS", "2250 22nd Street, Oceano", 2.1, 100, "Owned"),
        ("South Dolliver", "DO", "424 South Dolliver Street, Pismo Beach", 3.3, 100, "Owned")]


def basics(con):
    for i, (n, c, a, ac, cap, own) in enumerate(LOTS):
        lid = db.insert(con, "lots", dict(name=n, code=c, address=a, acres=ac, rated=cap, owned=own, sort=i))
        per = 25 if cap <= 400 else 30
        make_spaces(con, dict(id=lid, code=c), [chr(65 + k // 26 - 1) * (k >= 26) + chr(65 + k % 26) for k in range(cap // per)], per, 45)
    for n in range(1, 401):
        db.insert(con, "sites", dict(number=str(n), loop=f"{(n - 1) // 50 * 50 + 1}-{(n - 1) // 50 * 50 + 50}", max_length=SIZES[str(n)], longer_ok=int(SIZES[str(n)] == 42), amps="30/50", status="Open", rate_add=0,
                                     max_stay=14 if n <= 26 else None))
    db.set_setting(con, "site_sizes_loaded", "1")
    for cls, amt in (("Prime", 126), ("Non-prime", 111)):
        db.insert(con, "rates", dict(cls=cls, start="2026-01-01", nightly=amt, notes="Published starting rate for 2026/2027"))
    y = db.today().year
    for yy in (y, y + 1):
        fill(con, yy)


FIRST = "Alan Barbara Carl Denise Ed Frances Gary Helen Ivan Joyce Ken Linda Mike Nora Oscar Pat Quinn Rosa Steve Tina Vern Wanda Yolanda Zach Beth Hank Irene Luis Marta Glenn".split()
LAST = "Abbott Barrios Calloway Dietz Eastman Fuentes Garrity Holloway Ingram Jessup Kessler Lindquist Marroquin Nesbitt Ortega Pruitt Quintero Radcliff Sandoval Thorne Ullman Vickers Whitlock Yates Zeller Ashby Bowen Crocker Delgado Farrow".split()
TOWN = "Bakersfield Fresno Visalia Hanford Tulare Porterville Clovis Santa_Maria Paso_Robles Lemoore".split()
RVS = [("Travel trailer", "Coastline", ["24RB", "28BH", "31QS"]), ("Fifth wheel", "Sierra Ridge", ["320RL", "355MB", "289RK"]), ("Toy hauler", "Dune Runner", ["26FS", "30G"]),
       ("Travel trailer", "Meadowlark", ["22FB", "27RL"]), ("Motorhome", "Crestway", ["30A", "36DP"]), ("Tent trailer", "Pop & Go", ["10S"])]


def sample(con):
    """Everyone here is invented. Emails use example.com, phones use 555-01xx, plates start with SMP."""
    R, t = random.Random(805), db.today()
    D = lambda n: (t + timedelta(n)).isoformat()
    con.execute("UPDATE calendar_years SET status='Published'")
    db.set_setting(con, "online_live", True)
    ids, share_no = [], 101
    for i in range(300):
        name = f"{LAST[i % 30]}, {FIRST[(i * 7 + i // 30) % 30]}"
        sh = i < 190
        aid = db.insert(con, "accounts", dict(account_no=str(10001 + i), name=name, roles="Shareholder" if sh else "Customer", phone=f"(559) 555-01{i % 100:02d}",
                                              email=f"guest{i + 1}@example.com", city=R.choice(TOWN).replace("_", " "), state="CA", status="Active"))
        ids.append(aid)
        if sh:
            for _ in range(2 if i % 17 == 0 else 1):
                db.insert(con, "shares", dict(cert_no=str(share_no), account_id=aid, vesting=" ".join(reversed(name.split(", "))), acquired=D(-R.randint(200, 9000)), status="Active"))
                share_no += 1
        if i % 6 == 0:
            db.insert(con, "contacts", dict(account_id=aid, name=f"{R.choice(FIRST)} {name.split(',')[0]}", relation=R.choice(["Spouse", "Son", "Daughter"]), phone=f"(559) 555-01{(i + 40) % 100:02d}", may_use_rv=1, may_book=i % 12 == 0))
    vend = [db.insert(con, "accounts", dict(account_no=str(10400 + i), name=n, roles="Vendor", service=s, phone=f"(805) 555-01{70 + i}", email=f"service{i + 1}@example.com", city="Arroyo Grande", state="CA", status="Active"))
            for i, (n, s) in enumerate([("Sample Mobile RV Repair", "RV repair"), ("Sample Tire Shop", "Tires"), ("Sample Laundry Supply", "Laundry supplies"), ("Sample Propane", "Propane")])]
    # Stored RVs
    spaces = [r["id"] for r in con.execute("SELECT id FROM spaces")]
    R.shuffle(spaces)
    pick, rvs = [], []
    lots = {}
    for r in con.execute("SELECT s.id, l.code FROM spaces s JOIN lots l ON l.id=s.lot_id ORDER BY s.lot_id, s.id"):
        lots.setdefault(r["code"], []).append(r["id"])
    for code, n in (("AP", 150), ("SD", 90), ("SR", 45), ("FS", 50), ("DL", 40), ("TS", 30), ("DO", 35)):
        pick += [s for s in lots[code][: int(n * 1.12)] if R.random() < 0.9][:n]
    for i, sp in enumerate(pick):
        kind, make, models = R.choice(RVS)
        ln = {"Tent trailer": 14}.get(kind, R.choice([22, 24, 26, 28, 30, 31, 33, 35, 38]))
        since = R.randint(300, 3000)
        old = R.random()
        tid = db.insert(con, "trailers", dict(account_id=ids[i % 300], kind=kind, slides="None" if kind == "Tent trailer" else ["None", "Driver side", "Passenger side", "Both sides", None][(i * 7 + i // 5) % 5], year=R.randint(2005, 2025), make=make, model=R.choice(models), length=ln, plate=f"SMP{i + 1001}",
            reg_state="CA", reg_expires=D(R.randint(-240, 30) if old < .14 else R.randint(40, 360)), ins_expires=D(R.randint(-60, 340)), status="Active", space_id=sp, location="Storage",
            stored_since=D(-since), monthly=monthly_rate(con, ln), paid_through=D(R.choice([7, 7, 7, 38, 160, -10, -45] if old < .3 else [7, 38, 160])), key_tag=f"K{i + 1:03d}"))
        rvs.append(tid)
        db.update(con, "accounts", ids[i % 300], {"roles": ("Shareholder" if i % 300 < 190 else "Customer") + ", Storage customer"})
        # The day it last moved
        last = R.choices([R.randint(3, 100), R.randint(100, 235), R.randint(241, 360), R.randint(366, min(since + 366, 1100))], [70, 18, 7, 5])[0]
        if last < since:
            for back in (last, last + 5, last + R.randint(60, 200), last + R.randint(210, 330)):
                if back < since:
                    db.insert(con, "trailer_events", dict(trailer_id=tid, at=D(-back) + " 11:30:00", source="Tow board", kind="Moved", detail="Tow to storage" if back == last else "Tow to resort", counts=1))
        for pos in ("Left front", "Right front", "Left rear", "Right rear")[: 2 if ln < 24 else 4]:
            age = R.randint(200, 1600) if old > .22 else R.randint(1700, 3300)
            made = t - timedelta(age)
            wk = min(52, made.timetuple().tm_yday // 7 + 1)
            if i % 9:
                db.insert(con, "tires", dict(trailer_id=tid, position=pos, dot=f"{wk:02d}{made:%y}", made=(date(made.year, 1, 1) + timedelta(weeks=wk - 1)).isoformat(), condition="Cracking" if age > 2600 else "Good", checked=D(-R.randint(5, 300)), status="On RV"))
    for i, (ti, kind, title, st, due, pr) in enumerate([
            (3, "Repair", "Replace left rear tire, sidewall cracking", "Waiting for owner OK", -6, "Unsafe to tow"), (11, "Maintenance", "Repack wheel bearings", "Scheduled", 5, "Normal"),
            (18, "Repair", "Water stain by the front window, find the leak", "In the shop", 2, "Soon"), (27, "Winterize", "Winterize water lines", "Scheduled", 3, "Normal"),
            (34, "Maintenance", "Battery test and top-up", "Requested", 9, "Normal"), (41, "Repair", "Slide-out won't fully close", "Waiting for parts", 12, "Soon"),
            (52, "Wash", "Wash and wax before delivery", "Requested", 4, "Normal"), (60, "Inspection", "Yearly roof seal inspection", "Requested", 20, "Normal"),
            (66, "Repair", "Broken marker light", "Requested", -2, "Normal"), (71, "Maintenance", "Brake adjustment", "Done", -8, "Normal")]):
        db.insert(con, "work_orders", dict(trailer_id=rvs[ti], kind=kind, title=title, status=st, due=D(due), priority=pr, vendor_id=vend[1] if "tire" in title else vend[0],
                                           repeat_months=12 if kind in ("Inspection", "Maintenance") else None, completed=D(-8) if st == "Done" else None))
    from modules.grounds.module import sample as grounds
    grounds(con)
    # Reservations go through the real rules, so the sample can't break them.
    from modules.reservations import rules
    from core.registry import Problem
    sites = [r["id"] for r in con.execute("SELECT id FROM sites ORDER BY id")]
    by_acct = {}
    for r in con.execute("SELECT id, account_id FROM trailers"):
        by_acct.setdefault(r["account_id"], r["id"])
    made_n = tries = 0
    while made_n < 620 and tries < 5000:
        tries += 1
        n, start = R.choice([2, 3, 3, 4, 5, 7, 10]), R.choices([R.randint(0, 14), R.randint(5, 45), R.randint(30, 185)], [5, 3, 3])[0]
        a = t + timedelta(start)
        if a.weekday() == 5:
            a -= timedelta(1)
        if a < t:
            continue
        b = a + timedelta(n)
        if b.weekday() == 5:
            b += timedelta(1)
        k = R.randrange(300)
        rv = by_acct.get(ids[k])
        try:
            rid, q = rules.book(con, dict(account_id=ids[k], site_id=R.choice(sites), arrive=str(a), depart=str(b), use_free=k < 190, trailer_id=rv, guests=R.randint(1, 6), pets=R.randint(0, 2), deliver=made_n % 5 == 0), "sample")
        except Problem:
            continue
        if q["total"]:
            db.insert(con, "payments", dict(date=t.isoformat(), account_id=ids[k], reservation_id=rid, kind="Payment", amount=q["total"], method="Card terminal"))
        made_n += 1
    # Give today some life: stays already under way, and tows on the board
    for i, r in enumerate(db.rows(con, "SELECT * FROM reservations WHERE arrive=? LIMIT 40", (t.isoformat(),))):
        if i % 3 == 0:
            db.update(con, "reservations", r["id"], {"status": "Checked in"})
    for i, m in enumerate(db.rows(con, "SELECT id, date FROM moves ORDER BY date LIMIT 24")):
        db.update(con, "moves", m["id"], dict(status=["Scheduled", "On the road", "Requested"][i % 3] if m["date"] <= D(1) else "Requested", driver=["Driver 1", "Driver 2"][i % 2], time=f"{9 + i % 6:02d}:00"))
    for i in range(3):
        free = con.execute("SELECT id FROM sites WHERE max_length>=35 AND id NOT IN (SELECT site_id FROM reservation_nights) LIMIT 1").fetchone()
        a = t + timedelta(18 + i * 7)
        a += timedelta((0 - a.weekday()) % 7)
        try:
            rid, q = rules.book(con, dict(account_id=ids[250 + i], site_id=free[0] if free else sites[i], arrive=str(a), depart=str(a + timedelta(3)), rv_length=28, rv_kind='Travel trailer', rv_slides='None', guests=2), "online", online=True, status="Pending")
            db.update(con, "reservations", rid, {"hold_until": D(1) + f" {10 + i}:00:00"})
        except Problem:
            pass
    for i in range(24):
        db.insert(con, "storage_waitlist", dict(account_id=ids[200 + i], added=D(-400 + i * 12), length=R.choice([24, 28, 31, 35]), kind="Travel trailer", status="Waiting"))
    db.insert(con, "share_transfers", dict(share_id=5, from_id=ids[4], to_id=ids[210], kind="Sale", date=D(20), status="Documents in"))
    db.insert(con, "share_transfers", dict(share_id=9, from_id=ids[8], to_id=ids[215], kind="Inheritance", date=D(35), status="Requested"))
    for s, k, d in (("Call back about storage waiting list", "Call", 0), ("Mail 2027 prime calendar to shareholders", "Letter", 6), ("Order laundry supplies", "Task", 2)):
        db.insert(con, "activities", dict(account_id=R.choice(ids), kind=k, subject=s, due=D(d), status="Open"))
    # A couple dozen RVs are away from storage right now
    busy = {r[0] for r in con.execute("SELECT trailer_id FROM moves WHERE status NOT IN ('Done','Cancelled')")}
    home = [x for x in rvs if x not in busy]
    for x in R.sample(home, 24):
        n, own = R.randint(1, 8), R.random() < .4
        con.execute("DELETE FROM trailer_events WHERE trailer_id=? AND at>=?", (x, D(-n - 25)))
        db.insert(con, "trailer_events", dict(trailer_id=x, at=D(-n) + " 10:30:00", source="Tow board", kind="Moved", detail="Owner took out" if own else "Tow to resort", counts=1))
        db.update(con, "trailers", x, {"location": "Out" if own else "Resort"})
    from modules.activity import sample as cameras
    cameras.load(con)
