"""The booking rules, in one place. The front desk and the online page both use these."""
from datetime import date, timedelta

from core import db
from core.registry import Problem
from modules.calendar.module import night_info, published
from modules.shareholders.module import balances, benefit_year

ACTIVE = ("Pending", "Confirmed", "Checked in")


def parse(a, b):
    try:
        a, b = date.fromisoformat(a), date.fromisoformat(b)
    except (TypeError, ValueError):
        raise Problem("Pick an arrival and a departure date.")
    if b <= a:
        raise Problem("Departure has to be after arrival.")
    if (b - a).days > 120:
        raise Problem("That stay is longer than 120 nights.")
    return a, b


def month_opens(con, y, m):
    """The day a month opens for booking: a set date if there is one, otherwise the 1st, some months ahead."""
    key = f"{y}-{m:02d}"
    for part in db.setting(con, "open_dates").replace("\n", ",").split(","):
        if part.strip().startswith(key + "="):
            return date.fromisoformat(part.strip().split("=")[1].strip())
    back = y * 12 + m - 1 - db.setting(con, "book_ahead_months")
    return date(back // 12, back % 12 + 1, 1)


def rate_for(con, night, cls):
    r = db.val(con, "SELECT nightly FROM rates WHERE cls=? AND start<=? ORDER BY start DESC, id DESC LIMIT 1", (cls, night))
    if r is None:
        raise Problem(f"No {cls.lower()} rate is set for {night}. Add one under Rates.")
    return r


def expire_holds(con):
    """Unpaid online requests let go of their site when the hold runs out."""
    for r in db.rows(con, """SELECT id FROM reservations WHERE status='Pending' AND hold_until<? AND
                             NOT EXISTS(SELECT 1 FROM payments p WHERE p.reservation_id=reservations.id)""", (db.now(),)):
        con.execute("DELETE FROM reservation_nights WHERE reservation_id=?", (r["id"],))
        con.execute("UPDATE moves SET status='Cancelled' WHERE reservation_id=? AND status<>'Done'", (r["id"],))
        db.update(con, "reservations", r["id"], {"status": "Cancelled", "cancel_note": "Hold ran out unpaid"})
        db.log(con, None, "released hold", "reservations", r["id"])


def quote(con, account_id, site_id, arrive, depart, free=False, length=0, rid=0, online=False, rv=None):
    """Price a stay and list every rule it breaks. 'stop' can never be booked; 'rules' a manager may override."""
    a, b = parse(arrive, depart)
    nights = [a + timedelta(i) for i in range((b - a).days)]
    info, stop, rules, notes = night_info(con, a, b), [], [], []
    kind = {n: (info.get(n.isoformat()) or {}).get("cls", "Non-prime") for n in nights}
    site = db.one(con, "SELECT * FROM sites WHERE id=?", (site_id,)) if site_id else None
    today = db.today()

    if site:
        clash = db.rows(con, """SELECT DISTINCT r.conf_no FROM reservation_nights n JOIN reservations r ON r.id=n.reservation_id
                                WHERE n.site_id=? AND n.night>=? AND n.night<? AND r.id<>?""", (site_id, str(a), str(b), rid))
        if clash:
            stop.append(f"Site {site['number']} is already booked on some of these nights ({', '.join(c['conf_no'] for c in clash)}).")
        if site["status"] != "Open":
            stop.append(f"Site {site['number']} is {site['status'].lower()}.")
        if length and site["max_length"] and length > site["max_length"]:
            if site["longer_ok"]:
                rules.append(f"Site {site['number']} is 42 ft or more. Check that a {length:g} ft RV fits before booking it.".replace("42", str(site["max_length"]), 1))
            else:
                rules.append(f"A {length:g} ft RV is too long for site {site['number']} ({site['max_length']} ft).")
        from modules.grounds.module import check
        broken, notes = check(con, site, {**(rv or {}), "length": length}, online)
        rules += broken
        if site["max_stay"] and len(nights) > site["max_stay"]:
            rules.append(f"Site {site['number']} has a {site['max_stay']}-night limit.")
    if a < today:
        (stop if online else rules).append("Arrival is in the past.")
    if len(nights) > db.setting(con, "max_stay"):
        rules.append(f"The longest stay is {db.setting(con, 'max_stay')} nights in a row.")
    for y in sorted({n.year for n in nights}):
        if not published(con, y):
            rules.append(f"The {y} calendar isn't published yet.")

    # Weekends: both Friday and Saturday
    if db.setting(con, "weekend_minimum"):
        have = set(nights)
        for n in nights:
            if (n.weekday() == 4 and n + timedelta(1) not in have) or (n.weekday() == 5 and n - timedelta(1) not in have):
                rules.append("Weekend stays need both Friday and Saturday nights.")
                break
    # Holiday minimums. A stay that only touches the holiday still has to meet it.
    for label, mn in sorted({(i["label"] or "This holiday", i["min_nights"]) for i in info.values() if (i["min_nights"] or 0) > len(nights)}):
        rules.append(f"{label} has a {mn}-night minimum.")

    # Booking window goes by arrival. Running on into an unopened prime month needs a head start.
    opens = month_opens(con, a.year, a.month)
    if today < opens:
        rules.append(f"{a:%B %Y} opens for booking on {opens:%B} {opens.day}, {opens.year}.")
    else:
        lead = db.setting(con, "prime_lead_days")
        for n in nights:
            if kind[n] == "Prime" and today < month_opens(con, n.year, n.month):
                if (n - a).days < lead:
                    rules.append(f"To run into {n:%B} before it opens, arrive at least {lead} days before the first prime night.")
                break

    # Shareholder nights, year by year; anything over the balance is charged.
    plan, bal = [], {}
    if free and account_id:
        for y in {benefit_year(con, n) for n in nights}:
            bal[y] = balances(con, account_id, y, rid)
        if not any(x["shares"] for x in bal.values()):
            stop.append("This account doesn't hold an active share, so it has no free nights.")
    elif free:
        stop.append("Pick the shareholder before using free nights.")
    left = {y: {"Prime": x["prime_left"], "Non-prime": x["nonprime_left"]} for y, x in bal.items()}
    cap, full, shares = db.setting(con, "free_site_cap"), [], max([x["shares"] for x in bal.values()] or [0])
    for n in nights:
        cls, iso, is_free = kind[n], n.isoformat(), False
        if free and left:
            y = benefit_year(con, n)
            if left[y][cls] > 0:
                left[y][cls] -= 1
                is_free = True
                if db.val(con, "SELECT COUNT(*) FROM reservation_nights WHERE night=? AND free=1 AND reservation_id<>?", (iso, rid)) >= cap:
                    full.append(iso)
                same = db.val(con, """SELECT COUNT(*) FROM reservation_nights n JOIN reservations r ON r.id=n.reservation_id
                                      WHERE n.night=? AND n.free=1 AND r.account_id=? AND r.id<>?""", (iso, account_id, rid))
                if same >= shares:
                    msg = "Free nights cover one site per share at a time."
                    if msg not in rules:
                        rules.append(msg)
        rate = 0 if is_free else round(rate_for(con, iso, cls) + ((site or {}).get("rate_add") or 0), 2)
        plan.append(dict(night=iso, cls=cls, free=is_free, rate=rate, label=(info.get(iso) or {}).get("label")))
    if full:
        rules.append(f"All {cap} shareholder sites are taken on {full[0]}" + (f" and {len(full) - 1} more nights." if len(full) > 1 else "."))

    sub = round(sum(p["rate"] for p in plan), 2)
    taxes = [dict(label=l, pct=db.setting(con, k), amount=round(sub * db.setting(con, k) / 100, 2))
             for k, l in (("tax_bed", "City bed tax"), ("tax_lodging", "Lodging district"), ("tax_tourism", "Tourism marketing district"))]
    tax = round(sum(t["amount"] for t in taxes), 2)
    c = lambda cls, fr: sum(1 for p in plan if p["cls"] == cls and p["free"] == fr)
    return dict(nights=len(nights), plan=plan, stop=stop, rules=rules, notes=notes, subtotal=sub, taxes=taxes, tax=tax, total=round(sub + tax, 2),
                free_prime=c("Prime", True), free_nonprime=c("Non-prime", True), paid_prime=c("Prime", False), paid_nonprime=c("Non-prime", False),
                balances=[bal[y] for y in sorted(bal)])


def book(con, data, user, rid=0, online=False, override=None, status="Confirmed", fee=0):
    """Create or change a reservation. Runs inside a write lock, so what was checked is what gets saved."""
    from core.crud import save
    expire_holds(con)
    old = db.one(con, "SELECT * FROM reservations WHERE id=?", (rid,)) if rid else None
    if rid and (not old or old["status"] not in ACTIVE):
        raise Problem("Only an active reservation can be changed.")
    if not data.get("account_id"):
        raise Problem("Pick who the reservation is for.")
    acct = db.one(con, "SELECT * FROM accounts WHERE id=?", (data["account_id"],))
    if not acct:
        raise Problem("That account no longer exists.")
    if not data.get("site_id") or not db.val(con, "SELECT 1 FROM sites WHERE id=?", (data["site_id"],)):
        raise Problem("Pick a site.")
    rv = db.one(con, "SELECT * FROM trailers WHERE id=?", (data.get("trailer_id"),)) if data.get("trailer_id") else None
    length = float(data.get("rv_length") or (rv or {}).get("length") or 0)
    kind, slides = (rv or {}).get("kind") or data.get("rv_kind") or None, (rv or {}).get("slides") or data.get("rv_slides") or None
    guests = int(data.get("guests") or 1)
    q = quote(con, acct["id"], data["site_id"], data.get("arrive"), data.get("depart"), bool(data.get("use_free")), length, rid, online,
              rv=dict(kind=kind, slides=slides))
    if old and old["status"] == "Checked in" and data["arrive"] == old["arrive"]:
        q["rules"] = [r for r in q["rules"] if r != "Arrival is in the past."]
    if guests > db.setting(con, "max_guests"):
        q["rules"].append(f"The limit is {db.setting(con, 'max_guests')} people on a site.")
    if acct["status"] == "Do not rent":
        q["rules"].append("This account is marked Do not rent.")
    if q["stop"]:
        raise Problem(q["stop"][0], stop=q["stop"])
    if q["rules"] and not override:
        raise Problem(q["rules"][0], rules=q["rules"])
    row = dict(account_id=acct["id"], site_id=data["site_id"], trailer_id=data.get("trailer_id") or None, arrive=data["arrive"], depart=data["depart"],
               use_type="Shareholder" if data.get("use_free") else "Paid", rv_desc=data.get("rv_desc") or None, rv_length=length or None, rv_kind=kind, rv_slides=slides,
               guests=guests, pets=int(data.get("pets") or 0), notes=data.get("notes"), nights=q["nights"],
               free_prime=q["free_prime"], free_nonprime=q["free_nonprime"], subtotal=q["subtotal"], tax=q["tax"],
               fees=round((old["fees"] or 0 if old else 0) + fee, 2))
    row["total"] = round(q["total"] + row["fees"], 2)
    if override:
        row["override_note"] = f"{user}: {override} [{'; '.join(q['rules'])}]" if q["rules"] else (old or {}).get("override_note")
    if not old:
        row.update(status=status, source="Online" if online else "Front desk")
    rid = save(con, "reservations", row, rid or None, user, system=True)
    if not old:
        db.update(con, "reservations", rid, {"conf_no": f"R{db.today():%y}{rid:05d}"})
    con.execute("DELETE FROM reservation_nights WHERE reservation_id=?", (rid,))
    con.executemany("INSERT INTO reservation_nights(site_id,night,reservation_id,cls,free,rate) VALUES(?,?,?,?,?,?)",
                    [(data["site_id"], p["night"], rid, p["cls"], int(p["free"]), p["rate"]) for p in q["plan"]])
    # Deliveries from storage follow the dates.
    if rv:
        want = data.get("deliver")
        for kind, day in (("Tow to resort", row["arrive"]), ("Tow to storage", row["depart"])):
            mv = db.one(con, "SELECT * FROM moves WHERE reservation_id=? AND kind=? AND status<>'Cancelled'", (rid, kind))
            if mv and mv["status"] != "Done":
                if want is False:
                    db.update(con, "moves", mv["id"], {"status": "Cancelled"})
                else:
                    db.update(con, "moves", mv["id"], {"date": day, "site_id": row["site_id"], "trailer_id": rv["id"]})
            elif not mv and want:
                save(con, "moves", dict(trailer_id=rv["id"], kind=kind, date=day, reservation_id=rid, site_id=row["site_id"], status="Requested",
                                        fee=db.setting(con, "tow_fee")), None, user, system=True)
    return rid, q


def money(con, r):
    paid = db.val(con, "SELECT IFNULL(SUM(CASE WHEN kind='Refund' THEN -amount ELSE amount END),0) FROM payments WHERE reservation_id=?", (r["id"],))
    return round(paid, 2), round((r["total"] or 0) - paid, 2)


def cancel_terms(con, r):
    """What a cancellation would refund today."""
    paid, _ = money(con, r)
    days = (date.fromisoformat(r["arrive"]) - db.today()).days
    fee = db.setting(con, "change_fee")
    ok = days >= db.setting(con, "refund_days")
    return dict(days=days, paid=paid, fee=fee if ok and paid else 0, refund=max(0, round(paid - fee, 2)) if ok else 0, in_time=ok)


def cancel(con, r, user, note="", undo_moves=True):
    if r["status"] not in ("Pending", "Confirmed"):
        raise Problem("Only a pending or confirmed reservation can be cancelled.")
    t = cancel_terms(con, r)
    con.execute("DELETE FROM reservation_nights WHERE reservation_id=?", (r["id"],))
    con.execute("UPDATE moves SET status='Cancelled' WHERE reservation_id=? AND status<>'Done'", (r["id"],))
    # What stays owed equals what the resort keeps, so the balance shows the refund due.
    db.update(con, "reservations", r["id"], {"status": "Cancelled", "cancel_note": note or None, "total": round(t["paid"] - t["refund"], 2)})
    db.log(con, user, "cancelled", "reservations", r["id"], t)
    return t
