"""Run with: python tests/test_rules.py   Uses a throwaway database."""
import os, sys, tempfile, threading
os.environ["PCV_DATA"] = tempfile.mkdtemp()
os.environ["PCV_TODAY"] = "2026-12-24"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import server
from core import db
from modules.calendar.module import build_year

H = {"X-Requested-With": "pcv"}
c = server.staff_app.test_client()
n_ok = 0


def ok(cond, what):
    global n_ok
    if not cond:
        raise AssertionError(what)
    n_ok += 1


def post(u, j, code=200, cl=c, m="post"):
    r = getattr(cl, m)(u, json=j, headers=H)
    ok(r.status_code == code, f"{u} gave {r.status_code}: {r.get_data(as_text=True)[:300]}")
    return r.json


ok(c.get("/api/t/accounts").status_code == 401, "no login, no data")
ok(c.post("/api/setup", json={}).status_code == 403, "requests from other sites are blocked")
post("/api/setup", dict(username="boss", password="correct horse"))
post("/api/setup", dict(username="evil", password="correct horse"), 403)
ok(len(c.get("/api/t/spaces").json["rows"]) == 2100 and len(c.get("/api/t/sites").json["rows"]) == 400, "lots and sites")

# ---- calendar matches the published 2026 dates
y = {d.isoformat(): v for d, v in build_year(2026).items()}
P = lambda d: y.get(d, ("Non-prime",))[0] == "Prime"
for d in ("2026-05-29", "2026-08-31", "2026-09-04", "2026-09-06", "2026-11-20", "2026-11-30", "2026-12-26", "2026-12-31", "2026-09-11", "2026-10-31"):
    ok(P(d), d + " should be prime")
for d in ("2026-05-28", "2026-09-01", "2026-09-07", "2026-11-19", "2026-12-01", "2026-12-25", "2026-09-13"):
    ok(not P(d), d + " should be non-prime")

A = lambda name, **k: post("/api/t/accounts", dict(name=name, **k))["id"]
sh, sh2, cu = A("Holder, One"), A("Holder, Two"), A("Guest, Paying")
share = post("/api/t/shares", dict(cert_no="1", account_id=sh))["id"]
post("/api/t/shares", dict(cert_no="1", account_id=sh2), 400)
bal = lambda a, i: c.get(f"/api/shareholders/{a}/balance").json["years"][i]
site = lambda n: next(s["id"] for s in c.get("/api/t/sites").json["rows"] if s["number"] == str(n))
s50, s51, s47 = site(50), site(51), site(47)
R = lambda a, s, x, z, **k: dict(account_id=a, site_id=s, arrive=x, depart=z, **k)

r = post("/api/reservations", R(cu, s50, "2027-03-01", "2027-03-04"), 400)
ok("published" in r["error"], "draft calendars can't be booked")
for yy in (2026, 2027):
    post(f"/api/calendar/{yy}/status", dict(publish=True))

# ---- money: 3 nights at 111, taxes 11 + 1.5 + 2
r = post("/api/reservations", R(cu, s50, "2027-03-01", "2027-03-04"))
ok((r["quote"]["subtotal"], r["quote"]["tax"], r["quote"]["total"]) == (333, 48.29, 381.29), r["quote"])
paid_id = r["id"]
ok("already booked" in post("/api/reservations", R(cu, s50, "2027-03-03", "2027-03-05"), 400)["error"], "double booking")
post("/api/reservations", R(cu, s50, "2027-03-04", "2027-03-05"), 200)  # same-day turnover is fine
ok("Friday and Saturday" in post("/api/reservations", R(cu, s51, "2027-03-05", "2027-03-06"), 400)["error"], "weekend minimum")
ok("3-night" in str(post("/api/reservations", R(cu, s51, "2027-02-12", "2027-02-14"), 400)["rules"]), "Presidents' Day minimum")
ok("opens for booking on January 2, 2027" in post("/api/reservations", R(cu, s51, "2027-07-05", "2027-07-08"), 400)["error"], "July isn't open")
ok("29 nights" in str(post("/api/reservations", R(cu, s51, "2027-01-11", "2027-02-19"), 400)["rules"]), "longest stay")
ok("14-night" in str(post("/api/reservations", R(cu, site(5), "2027-01-11", "2027-02-01"), 400)["rules"]), "creek sites limit")
ok("free nights" in post("/api/reservations", R(cu, s51, "2027-03-08", "2027-03-10", use_free=True), 400)["error"], "customers have no free nights")

# ---- free nights: counted by type, returned on cancel, extra nights charged
r = post("/api/reservations", R(sh, s51, "2027-05-26", "2027-06-02", use_free=True))
b = bal(sh, 1)
ok((r["quote"]["free_prime"], r["quote"]["free_nonprime"], r["quote"]["total"]) == (3, 4, 0), r["quote"])  # Fri-Sun of Memorial Day weekend are prime, the other four are not
ok(b["prime_used"] + b["nonprime_used"] == 7, b)
ok("one site per share" in str(post("/api/reservations", R(sh, s50, "2027-05-26", "2027-05-28", use_free=True), 400)["rules"]), "one site per share")
t = post(f"/api/reservations/{r['id']}/status", dict(status="Cancelled"))
ok(bal(sh, 1)["prime_left"] == 25 and bal(sh, 1)["nonprime_left"] == 20, "nights come back")
r = post("/api/reservations", R(sh, s51, "2027-01-11", "2027-02-05", use_free=True))
ok((r["quote"]["free_nonprime"], r["quote"]["paid_nonprime"]) == (20, 5), "20 free then 5 paid")
post("/api/t/night_trades", dict(account_id=sh, year=2027, prime_given=26), 400)
tr = post("/api/t/night_trades", dict(account_id=sh, year=2027, prime_given=5))["id"]
ok((bal(sh, 1)["prime_left"], bal(sh, 1)["nonprime_left"]) == (20, 10), "5 prime traded for 10")
post("/api/t/night_trades", dict(account_id=sh, year=2027, prime_given=1))

# ---- changing a stay keeps its own nights out of the way, and moves the site
post(f"/api/reservations/{paid_id}", R(cu, s51, "2027-03-02", "2027-03-05", charge_fee=True), m="put")
row = c.get(f"/api/t/reservations/{paid_id}").json["row"]
ok(row["fees"] == 10 and row["total"] == 391.29 and row["site_id"] == s51, row)
post("/api/reservations", R(cu, s50, "2027-03-01", "2027-03-03"))

# ---- payments and refunds
post("/api/t/payments", dict(reservation_id=paid_id, amount=391.29, method="Check", ref="4111 1111 1111 1111"), 400)
post("/api/t/payments", dict(reservation_id=paid_id, amount=391.29, method="Check", ref="1022"))
ok(c.get(f"/api/t/reservations/{paid_id}").json["row"]["balance"] == 0, "paid up")
t = post(f"/api/reservations/{paid_id}/status", dict(status="Cancelled"))
ok(t["refund"] == 381.29, t)
ok(c.get(f"/api/t/reservations/{paid_id}").json["row"]["balance"] == -381.29, "refund shows as owed")
r = post("/api/reservations", R(cu, s51, "2026-12-28", "2026-12-31"))
post("/api/t/payments", dict(reservation_id=r["id"], amount=r["quote"]["total"], method="Cash"))
ok(post(f"/api/reservations/{r['id']}/status", dict(status="Cancelled"))["refund"] == 0, "too late to refund")

# ---- share transfer moves the share
t = post("/api/t/share_transfers", dict(share_id=share, to_id=sh2, date="2026-12-24", price=60000))["id"]
ok(c.get(f"/api/t/shares/{share}").json["row"]["account_id"] == sh, "not yet")
post(f"/api/t/share_transfers/{t}", dict(status="Recorded"), m="put")
ok(c.get(f"/api/t/shares/{share}").json["row"]["account_id"] == sh2, "moved")
post(f"/api/t/share_transfers/{t}", dict(price=1), 400, m="put")

# ---- storage, tows, tires, work
sp = c.get("/api/t/spaces").json["rows"][:3]
rv = post("/api/t/trailers", dict(account_id=sh2, make="Test", length=42, space_id=sp[0]["id"], plate="abc-123", stored_since="2025-01-01", reg_expires="2026-12-01"))["id"]
v = c.get(f"/api/t/trailers/{rv}").json["row"]
ok(v["plate"] == "ABC123" and v["location"] == "Storage" and v["monthly"] == 89.1, v)
ok("already belongs" in post("/api/t/trailers", dict(account_id=cu, make="Other", space_id=sp[0]["id"]), 400)["error"], "one RV per space")
care = lambda: next(x for x in c.get("/api/care/overview").json["rows"] if x["id"] == rv)
ok(care()["reg"] == "bad" and care()["idle"] == "bad" and care()["idle_days"] == 722, care())
post("/api/activity/look", dict(trailer_id=rv, note="ok"))
ok(care()["idle_days"] == 722, "a walk-by isn't use")
post("/api/t/tires", dict(trailer_id=rv, position="Left front", dot="5519"), 400)
ti = post("/api/t/tires", dict(trailer_id=rv, position="Left front", dot="DOT XYZ 2319"))["id"]
ok(care()["tires"] == "bad" and care()["tire_age"] == 7.6, care())
post("/api/t/tires", dict(trailer_id=rv, position="Left front", dot="1025"), 400)
post(f"/api/t/tires/{ti}", dict(status="Replaced"), m="put")
post("/api/t/tires", dict(trailer_id=rv, position="Left front", dot="1025"))
ok(care()["tires"] == "ok", "new tire")
w = post("/api/t/work_orders", dict(trailer_id=rv, title="Bearings", repeat_months=12))["id"]
post(f"/api/t/work_orders/{w}", dict(status="Done"), m="put")
ws = c.get("/api/t/work_orders").json["rows"]
ok(len(ws) == 2 and any(x["due"] == "2027-12-24" and x["status"] == "Requested" for x in ws), "next job added")
r = post("/api/reservations", R(sh2, s47, "2027-04-05", "2027-04-08", use_free=True, trailer_id=rv, deliver=True))
mv = c.get("/api/t/moves").json["rows"]
ok({(m["kind"], m["date"]) for m in mv} == {("Tow to resort", "2027-04-05"), ("Tow to storage", "2027-04-08")}, mv)
post(f"/api/reservations/{r['id']}", R(sh2, s47, "2027-04-06", "2027-04-09", use_free=True, trailer_id=rv, deliver=True), m="put")
ok({m["date"] for m in c.get("/api/t/moves").json["rows"]} == {"2027-04-06", "2027-04-09"}, "tows follow the stay")
m = post("/api/t/moves", dict(trailer_id=rv, kind="Owner took out", date="2026-12-24"))["id"]
post(f"/api/t/moves/{m}", dict(status="Done"), m="put")
ok(c.get(f"/api/t/trailers/{rv}").json["row"]["location"] == "Out" and care()["idle"] == "ok", "out and moving")

# ---- camera reads
p = server.portal_app.test_client()
ok(p.post("/hooks/plate", json={"plate": "ABC123"}).status_code == 401, "no key")
key = post("/api/activity/key", {})["key"]
K = {"X-PCV-Key": key}
ok(p.post("/hooks/plate", json={"plate": "ABC123"}, headers=K).status_code == 503, "off by default")
post("/api/settings", dict(settings=dict(camera_on=True, tow_fee=0)))
msg = {"eventType": "lpr", "data": [{"vehicle": {"license_plate": {"number": "abc 123"}}, "capturedAt": "2026-12-20T18:00:00Z", "device": {"id": "CAM9"}}, {"plate": "ZZZ999"}]}
ok(p.post("/hooks/plate", json=msg, headers=K).json["results"] == ["recorded", "not on file"], "reads")
ok(p.post("/hooks/plate", json=msg, headers=K).json["results"][0] == "duplicate", "duplicates skipped")
ev = c.get("/api/activity").json
ok(ev["events"][-1]["unplanned"] in (0, 1) and any(e["unplanned"] and e["at"] == "2026-12-20 10:00:00" for e in ev["events"]) and ev["dropped"] == 2, "local time, unplanned flag")

# ---- cameras: wrong lot, one day of use counted once, and samples that never touch real RVs
lots = {x["code"]: x["id"] for x in c.get("/api/t/lots").json["rows"]}
home = c.get(f"/api/t/spaces/{sp[0]['id']}").json["row"]["lot_id"]
other = next(i for i in lots.values() if i != home)
cam2 = post("/api/t/cameras", dict(name="Far gate", outside_id="FAR", lot_id=other, direction="Arriving"))["id"]
ok(p.post("/hooks/plate", json=dict(plate="ABC123", timestamp="2026-11-02T18:00:00Z", deviceId="FAR", confidence=0.97), headers=K).json["results"] == ["recorded"], "far")
e = next(x for x in c.get(f"/api/activity/rv/{rv}").json["rows"] if x["camera"] == "Far gate")
p.post("/hooks/plate", json=dict(plate="ABC123", timestamp="2026-10-02T18:00:00Z", deviceId="FAR", videoUrl="https://example.com/a.mp4", imageUrl="javascript:alert(1)"), headers=K)
v = next(x for x in c.get(f"/api/activity/rv/{rv}").json["rows"] if x["at"].startswith("2026-10-02"))
ok(v["video"] == "https://example.com/a.mp4" and v["image"] is None, "only https links are kept")
ok("Belongs at" in e["detail"] and e["unplanned"] == 1 and e["confidence"] == 97, e)
n = care()["moves_12m"]
p.post("/hooks/plate", json=dict(plate="ABC123", timestamp="2026-11-02T23:00:00Z", deviceId="CAM9"), headers=K)
ok(care()["moves_12m"] == n, "two reads in a day are one day of use")
ok("Sample reads are never added to real RVs" in post("/api/activity/sample", dict(on=True), 400)["error"], "no samples on real data")
fake = post("/api/t/trailers", dict(account_id=cu, make="Fake", plate="SMP9", space_id=sp[2]["id"]))["id"]
ok("turned on" in post("/api/activity/sample", dict(on=True), 400)["error"], "no samples while cameras are live")
c.delete(f"/api/t/trailers/{fake}", headers=H)

# ---- online booking
post(f"/api/shareholders/{sh2}/pin", dict(pin="482913"))
ok("pin" not in c.get("/api/t/accounts").get_data(as_text=True).lower().replace("spin", ""), "PINs never appear in lists")
G = dict(rv_kind="Travel trailer", rv_slides="None", site_id=s50, arrive="2027-04-19", depart="2027-04-22", rv_length=30, name="Web Guest", email="w@example.com", phone="8055550101", agree=True, guests=2)
post("/api/book", G, 503, p)
post("/api/settings", dict(settings=dict(online_live=True)))
post("/api/book", {**G, "agree": False}, 400, p)
r = post("/api/book", G, 200, p)["reservation"]
ok(r["status"] == "Pending" and r["hold_until"], r)
post("/api/book", {**G, "arrive": "2027-08-02", "depart": "2027-08-05"}, 400, p)
ok(post("/api/lookup", dict(conf_no=r["conf_no"], email="W@example.com"), 200, p)["reservation"]["site"] == "50", "lookup")
post("/api/lookup", dict(conf_no=r["conf_no"], email="x@example.com"), 404, p)
with db.write() as con:
    con.execute("UPDATE reservations SET hold_until='2020-01-01 00:00:00' WHERE conf_no=?", (r["conf_no"],))
p.get("/api/availability?arrive=2027-04-19&depart=2027-04-22")
ok(post("/api/lookup", dict(conf_no=r["conf_no"], email="w@example.com"), 200, p)["reservation"]["status"] == "Cancelled", "hold released")
no = c.get(f"/api/t/accounts/{sh2}").json["row"]["account_no"]
post("/api/signin", dict(account_no=no, pin="000000"), 401, p)
post("/api/signin", dict(account_no=no, pin="482913"), 200, p)
me = p.get("/api/info").json["member"]
ok(me["rvs"][0]["id"] == rv and me["balances"][1]["shares"] == 1, me)
r = post("/api/book", dict(site_id=s47, arrive="2027-05-10", depart="2027-05-13", free=True, trailer_id=rv, agree=True, guests=2), 200, p)["reservation"]
ok(r["status"] == "Confirmed" and r["total"] == 0, r)
other = next(x["id"] for x in c.get("/api/t/reservations").json["rows"] if x["account_id"] == cu)
post("/api/cancel", dict(id=other), 404, p)
for path in ("/api/t/accounts", "/api/me", "/api/backup", "/static/app.js", "/modules/storage/ui.js"):
    ok(p.get(path).status_code == 404, "booking site must not serve " + path)
q = server.portal_app.test_client()
for i in range(6):
    q.post("/api/signin", json=dict(account_no=no, pin="1"), headers=H)
post("/api/signin", dict(account_no=no, pin="482913"), 429, q)

# ---- site lengths from the map
S = {x["number"]: x for x in c.get("/api/t/sites").json["rows"]}
ok([S[k]["max_length"] for k in ("5", "6", "10", "3", "1", "28", "308", "337", "350", "398", "400")] == [24, 28, 30, 35, 40, 42, 40, 40, 24, 30, 35], "lengths")
ok(sum(x["longer_ok"] for x in S.values()) == 39, "42-or-more sites")
r = post("/api/reservations", R(cu, site(5), "2027-01-25", "2027-01-27", rv_length=28), 400)
ok("too long for site 5 (24 ft)" in r["error"], r)
r = post("/api/reservations", R(cu, site(48), "2027-01-25", "2027-01-27", rv_length=44), 400)
ok("42 ft or more" in r["error"], r)
post("/api/reservations", R(cu, site(48), "2027-01-25", "2027-01-27", rv_length=44, override="Measured, fits"))
nums = lambda k, u: {x["number"] for x in k.get(u).json.get("rows") or k.get(u).json.get("sites")}
a, b = nums(c, "/api/open-sites?arrive=2027-01-25&depart=2027-01-27&length=44"), nums(p, "/api/availability?arrive=2027-01-25&depart=2027-01-27&length=36")
ok(len(a) == 38 and "48" not in a, "staff see the longer-RV sites")
ok(b == {k for k, x in S.items() if x["max_length"] >= 40} - {"48", "51"}, "guests see only sites that fit")
ok(p.get("/api/availability?arrive=2027-01-25&depart=2027-01-27&length=44").json["sites"] == [], "44 ft guests call the office")
ok(p.get("/static/sitemap.js").status_code == 200 and p.get("/static/site-map.webp").status_code == 200, "map on the booking site")

# ---- upgrading a CRM that still has the 45 ft placeholders keeps lengths set by hand
from modules.reservations.module import load_sizes
with db.write() as con:
    con.execute("UPDATE sites SET max_length=45, longer_ok=NULL")
    con.execute("UPDATE sites SET max_length=33 WHERE number='7'")
    con.execute("DELETE FROM settings WHERE key='site_sizes_loaded'")
    load_sizes(con)
    con.execute("UPDATE sites SET max_length=45 WHERE number='29'")
    load_sizes(con)
S = {x["number"]: x["max_length"] for x in c.get("/api/t/sites").json["rows"]}
ok((S["5"], S["7"], S["28"], S["29"], S["30"]) == (24, 33, 42, 45, 40), "upgrade")

# ---- two people grab the same site at the same moment
res = []
def grab():
    k = server.staff_app.test_client()
    k.post("/api/login", json=dict(username="boss", password="correct horse"), headers=H)
    res.append(k.post("/api/reservations", json=R(cu, s50, "2027-06-07", "2027-06-10"), headers=H).status_code)
ts = [threading.Thread(target=grab) for _ in range(8)]
[t.start() for t in ts]; [t.join() for t in ts]
ok(sorted(res) == [200] + [400] * 7, res)

# ---- roles, overrides, modules, import, delete protection
for role, u in (("Storage yard", "yard"), ("Front desk", "desk"), ("Read only", "look")):
    post("/api/users", dict(username=u, role=role, password="longenough1"))
def login(u):
    k = server.staff_app.test_client(); post("/api/login", dict(username=u, password="longenough1"), 200, k); return k
yard, desk, look = login("yard"), login("desk"), login("look")
post("/api/reservations", R(cu, s51, "2027-06-07", "2027-06-10"), 403, yard)
post("/api/t/tires", dict(trailer_id=rv, position="Spare", dot="1025"), 200, yard)
post("/api/t/accounts", dict(name="x"), 403, look)
post("/api/reservations", R(cu, s51, "2027-03-05", "2027-03-06", override="because"), 403, desk)
r = post("/api/reservations", R(cu, s51, "2027-03-12", "2027-03-13", override="Storm damage move"))
ok("Friday" in c.get(f"/api/t/reservations/{r['id']}").json["row"]["override_note"], "override is written down")
for u in ("/api/users", "/api/settings", "/api/audit", "/api/backup"):
    ok(desk.get(u).status_code == 403, u)
post("/api/calendar/2027/paint", dict(nights=["2027-10-15"], cls="Prime", label="Clam Festival"), 403, desk)
post("/api/calendar/2027/paint", dict(nights=["2027-06-07"], cls="Non-prime", label="Test"))
ok(c.delete(f"/api/t/accounts/{sh2}", headers=H).status_code == 400, "used records can't be deleted")
e = post("/api/import/trailers", dict(rows=[dict(account_id=no, make="CSV"), dict(account_id="Nobody", make="Bad")]), 400)
ok(e["errors"] == ['Row 3: Owner "Nobody" wasn\'t found'] and len(c.get("/api/t/trailers").json["rows"]) == 1, e)
ok(post("/api/import/trailers", dict(rows=[dict(account_id=no, make="CSV", reg_expires="3/15/2027")]))["count"] == 1, "import")
post("/api/settings", dict(modules_off=["care"]))
off = [m["key"] for m in c.get("/api/me").json["modules"]]
ok("care" not in off and "activity" not in off and c.get("/api/care/overview").status_code == 404 and c.get("/api/dashboard").status_code == 200 and c.get("/api/yard/1").status_code == 200, off)
post("/api/settings", dict(modules_off=[]))
# ---- colors and side menu
K = "bg card ink soft line mute side side2 sideink sidehead sideon accent onaccent prime primebg non nonbg free paid ok okbg warn warnbg bad badbg watch watchbg fwarn fbad fwatch".split()
col = dict(name="Test", dark=False, c={k: "#112233" for k in K})
men = dict(name="M", groups=[dict(name="Desk", style="flyout", items=[dict(page="p/today", label="Home"), dict(label="More", items=[dict(page="t/sites"), dict(label="deep", items=[])]), dict(url="https://example.com", label="Web")])], hidden=["t/rates"])
use = lambda k, b, who="me", code=200, cl=c: post("/api/looks/use", dict(kind=k, who=who, body=b), code, cl)
use("colors", col, "everyone", 403, desk)
use("colors", {**col, "c": {**col["c"], "ink": "red;}body{display:none"}}, code=400)
use("menu", dict(groups=[]), code=400)
use("menu", dict(groups=[dict(name="x", items=[dict(url="javascript:alert(1)")])]), code=400)
use("colors", col, "everyone")
use("menu", men, cl=desk)
ok(desk.get("/api/me").json["look"]["colors"]["name"] == "Test" and c.get("/api/me").json["look"]["menu"] is None, "everyone and mine")
m = desk.get("/api/me").json["look"]["menu"]["groups"][0]
ok(m["style"] == "flyout" and m["items"][0]["label"] == "Home" and m["items"][1]["items"] == [dict(page="t/sites")], m)
ok(server.staff_app.test_client().get("/api/me").json["look"]["colors"]["name"] == "Test", "sign-in screen uses everyone's colors")
post("/api/looks", dict(kind="menu", name="Desk menu", body=men), cl=desk)
post("/api/looks", dict(kind="menu", name="desk MENU", body=men), 400, yard)
post("/api/looks", dict(kind="menu", name="x", body=men), 403, look)
lid = c.get("/api/looks").json["saved"][0]["id"]
ok(yard.delete(f"/api/looks/{lid}", headers=H).status_code == 403 and desk.delete(f"/api/looks/{lid}", headers=H).status_code == 200, "delete your own")
use("menu", None, cl=desk)
use("colors", None, "everyone")
ok(desk.get("/api/me").json["look"] == dict(colors=None, menu=None), "back to built-in")
ok(c.get("/api/backup").data[:6] == b"SQLite", "backup")
# ---- site and lot maintenance, and site rules
con = db.connect()
S = {str(r["number"]): r["id"] for r in db.rows(con, "SELECT id, number FROM sites")}
lot, sp = db.val(con, "SELECT id FROM lots"), db.one(con, "SELECT id, lot_id FROM spaces WHERE status='Open'")
con.close()
g1, g2, g3 = S["136"], S["298"], S["150"]
row = lambda t, i: c.get(f"/api/t/{t}/{i}").json["row"]
post("/api/t/grounds_jobs", dict(kind="Lighting"), 400, desk)
post("/api/t/grounds_jobs", dict(kind="Lighting", site_id=g1, lot_id=lot), 400, desk)
post("/api/t/grounds_jobs", dict(kind="Lighting", lot_id=lot), 403, look)
j1 = post("/api/t/grounds_jobs", dict(kind="Too tight to back in", site_id=g1, limit_ft=28), 200, yard)["id"]
ok(row("grounds_jobs", j1)["title"] == "Too tight to back in" and row("grounds_jobs", j1)["reported_by"] and row("grounds_jobs", j1)["reported_on"], "blanks filled")
js = post("/api/t/grounds_jobs", dict(kind="Lighting", space_id=sp["id"], closes=True), 200, yard)["id"]
ok(row("grounds_jobs", js)["lot_id"] == sp["lot_id"] and row("spaces", sp["id"])["status"] == "Closed", "space closed")
post(f"/api/t/grounds_jobs/{js}", dict(status="Done"), 200, yard, "put")
ok(row("spaces", sp["id"])["status"] == "Open" and row("grounds_jobs", js)["completed"] == "2026-12-24", "space reopened")
a1 = post("/api/t/grounds_jobs", dict(kind="Power pedestal", site_id=g3, closes=True), 200, desk)["id"]
a2 = post("/api/t/grounds_jobs", dict(kind="Broken sprinkler", site_id=g3, closes=True), 200, desk)["id"]
W = lambda site, **k: dict(account_id=cu, site_id=site, arrive="2027-06-07", depart="2027-06-10", **k)
ok(post("/api/quote", W(g3))["stop"], "closed site can't be booked")
post(f"/api/t/grounds_jobs/{a1}", dict(status="Done"), 200, desk, "put")
ok(row("sites", g3)["status"] == "Closed for repair", "still closed for the other job")
ok(c.delete(f"/api/t/grounds_jobs/{a2}", headers=H).status_code == 200 and row("sites", g3)["status"] == "Open", "deleting the last job reopens")
post(f"/api/t/sites/{g3}", dict(status="Held by office"), 200, c, "put")
a3 = post("/api/t/grounds_jobs", dict(kind="Other", site_id=g3, closes=True, repeat_months=3), 200, desk)["id"]
post(f"/api/t/grounds_jobs/{a3}", dict(status="Done"), 200, desk, "put")
ok(row("sites", g3)["status"] == "Held by office", "an office hold isn't undone by a repair")
ok([x["due"] for x in c.get("/api/t/grounds_jobs").json["rows"] if x["site_id"] == g3 and x["status"] == "Reported"] == ["2027-03-24"], "repeats")
post(f"/api/t/sites/{g3}", dict(status="Open"), 200, c, "put")
early = post("/api/reservations", W(g1, rv_length=32, rv_kind="Fifth wheel", rv_slides="None"), 200, desk)
RL = dict(site_id=g1, rule="Longest RV", rv_types="Any pull trailer", max_ft=28, reason="Tight turn", job_id=j1)
post("/api/t/site_rules", RL, 403, desk)
post("/api/t/site_rules", {**RL, "max_ft": None}, 400)
post("/api/t/site_rules", dict(site_id=g1, rule="Not for these RVs"), 400)
r1 = post("/api/t/site_rules", RL)["id"]
ok(row("site_rules", r1)["summary"] == "No pull trailers over 28 ft" and row("grounds_jobs", j1)["status"] == "Site rule added", row("site_rules", r1)["summary"])
post(f"/api/t/site_rules/{r1}", dict(status="Off"), 403, desk, "put")
ok(desk.delete(f"/api/t/site_rules/{r1}", headers=H).status_code == 403, "desk can't delete a rule")
ok([x["number"] for x in c.get("/api/grounds/conflicts").json["rows"]] == ["136"], "stay booked before the rule shows up")
K = lambda site, **k: post("/api/quote", {**W(site), "arrive": "2027-06-14", "depart": "2027-06-17", **k})
ok(K(g1, rv_length=30, rv_kind="Travel trailer")["rules"] and not K(g1, rv_length=30, rv_kind="Motorhome")["rules"] and not K(g1, rv_length=28, rv_kind="Travel trailer")["rules"], "length rule by type")
q = K(g1, rv_length=30)
ok(not q["rules"] and any("Ask about this RV" in x for x in q["notes"]), "staff are told to ask")
post("/api/t/site_rules", dict(site_id=g2, rule="No slide-outs", slide_side="Driver side", reason="Pedestal"))
L = lambda s: bool(K(g2, rv_length=20, rv_kind="Motorhome", rv_slides=s)["rules"])
ok((L("None"), L("Driver side"), L("Passenger side"), L("Both sides")) == (False, True, False, True), "slide sides")
late = {**W(g2, rv_length=20, rv_kind="Motorhome", rv_slides="Both sides"), "arrive": "2027-06-14", "depart": "2027-06-17"}
post("/api/reservations", late, 400, desk)
res = post("/api/reservations", {**late, "override": "Checked in person"})
nums = lambda cl, u: {x["number"] for x in cl.get(u).json["rows"]}
u = "/api/open-sites?arrive=2027-07-06&depart=2027-07-09&length=30&kind=Travel%20trailer&slides=Both%20sides"
ok("136" in nums(c, u) and "136" not in nums(desk, u), "only managers are offered it")
u = u.replace("length=30", "length=20")
ok("298" in nums(c, u) and not "298" in nums(desk, u) and "136" in nums(desk, u), "same for slide-outs")
pub = server.portal_app.test_client()
on = lambda x: {s["number"] for s in pub.get("/api/availability?arrive=2027-03-09&depart=2027-03-11&" + x).json["sites"]}
ok("298" in on("length=20&kind=Motorhome&slides=None") and "298" not in on("length=20&kind=Motorhome") and "298" not in on("length=20&kind=Motorhome&slides=Driver%20side"), "online")
post(f"/api/t/site_rules/{r1}", dict(effect="Just tell staff"), 200, c, "put")
q = K(g1, rv_length=32, rv_kind="Toy hauler")
ok(not q["rules"] and any("28 ft" in x for x in q["notes"]), "tell staff only")
post(f"/api/t/site_rules/{r1}", dict(show_guests=False), 200, c, "put")
s = next(x for x in pub.get("/api/availability?arrive=2027-03-09&depart=2027-03-11&length=20&kind=Motorhome&slides=None").json["sites"] if x["number"] == "136")
ok(s["notes"] == [], "private reasons stay private")
# ---- shortest RV, and one rule for a block of sites
big = sorted((s for s in c.get("/api/t/sites").json["rows"] if s["longer_ok"]), key=lambda s: int(s["number"]))
ok(len(big) == 39, len(big))
B = dict(rule="Shortest RV", block_ft=["42 ft or more"], min_ft=30, reason="For long RVs")
post("/api/t/site_rules", B, 403, desk)
for bad in (dict(min_ft=None), dict(site_id=g1), dict(block_ft=[]), dict(block_ft=[], block_sites="20-1"), dict(block_ft=[], block_sites="a-b"), dict(block_ft=[], block_sites="399-402"), dict(block_sites="1")):
    post("/api/t/site_rules", {**B, **bad}, 400)
r9 = post("/api/t/site_rules", B)["id"]
ok((row("site_rules", r9)["covers"], row("site_rules", r9)["summary"]) == ("All 42 ft or more sites", "No RVs under 30 ft"), row("site_rules", r9))
of = lambda i: next(x["sites"] for x in c.get("/api/grounds/rules").json["rows"] if x["id"] == i)
ok(set(of(r9)) == {s["id"] for s in big}, "covers every 42+ site")
g0, gl = big[0]["id"], big[-1]
ok(K(g0, rv_length=24)["rules"] and not K(g0, rv_length=30)["rules"] and not K(g2, rv_length=24, rv_slides="None")["rules"], "24 ft kept off 42+ only")
post("/api/reservations", {**W(g0, rv_length=24), "arrive": "2027-06-21", "depart": "2027-06-23"}, 400, desk)
two = on("length=24&kind=Travel%20trailer&slides=None")
ok(two and not two & {s["number"] for s in big} and not on("") & {s["number"] for s in big} and on("length=36&kind=Motorhome&slides=None") & {s["number"] for s in big}, "online")
post(f"/api/t/site_rules/{r9}", dict(block_skip=gl["number"]), 200, c, "put")
ok(len(of(r9)) == 38 and not K(gl["id"], rv_length=24)["rules"], "left out")
post(f"/api/t/sites/{g2}", dict(max_length=42, longer_ok=True), 200, c, "put")
ok(g2 in of(r9), "a site made longer joins the block")
post(f"/api/t/sites/{g2}", dict(max_length=28, longer_ok=False), 200, c, "put")
rn = post("/api/t/site_rules", dict(rule="No slide-outs", block_sites="1-3, 7"))["id"]
ok(of(rn) == [S[n] for n in ("1", "2", "3", "7")] and row("site_rules", rn)["covers"] == "Sites 1-3, 7", "by number")
ok(c.get(f"/api/grounds/conflicts?rule_id={rn}").json["rows"] == [], "conflicts for one rule")
post(f"/api/t/site_rules/{r9}", dict(status="Off"), 200, c, "put")
ok(not K(g0, rv_length=24)["rules"], "off")

# ---- the made-up database: every lot has cameras, and removing samples leaves the rest alone
import starter
with db.write() as con:
    for name in ("site_rules", "grounds_jobs", "trailer_events", "tires", "work_orders", "moves", "payments", "reservations", "reservation_nights", "trailers", "contacts", "activities", "night_trades", "share_transfers", "shares", "storage_waitlist", "portal_pins", "accounts", "cameras"):
        con.execute(f"DELETE FROM {name}")
    db.set_setting(con, "camera_on", False)
    starter.sample(con)
b = c.get("/api/cameras/board").json
per = {}
for x in b["cameras"]:
    per.setdefault(x["lot"], []).append(x["direction"])
ok(len([k for k in per if k]) == 7 and all(sorted(v) == ["Arriving", "Leaving"] for k, v in per.items() if k), per)
ok(b["sample"] > 1000 and all(x["last"] for x in b["cameras"]) and any(e["unplanned"] and not e["reviewed"] for e in b["reads"]), "reads everywhere")
ok(all(e["at"] <= db.now() for e in b["reads"]), "nothing from the future")
tow = len([e for e in c.get("/api/t/trailer_events").json["rows"] if e["source"] == "Tow board"])
post("/api/activity/sample", dict(on=True))
ok(abs(c.get("/api/cameras/board").json["sample"] - b["sample"]) < 40 and len(c.get("/api/cameras/board").json["cameras"]) == 15, "reloading doesn't pile up")
post("/api/activity/sample", dict(on=False))
b = c.get("/api/cameras/board").json
ok(b["sample"] == 0 and not b["cameras"] and len([e for e in c.get("/api/t/trailer_events").json["rows"] if e["source"] == "Tow board"]) == tow, "clean removal")
print(f"All {n_ok} checks passed")
