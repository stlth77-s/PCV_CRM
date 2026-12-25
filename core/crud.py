"""Lists, forms, look-ups, related records and imports for every declared table."""
import re
from datetime import datetime

from flask import Blueprint, g, jsonify, request

from . import db
from .auth import can_write, need_write, staff_only
from .registry import MODULES, TABLES, Problem, field

bp = Blueprint("crud", __name__)


def tdef(name):
    t = TABLES.get(name)
    if not t or t["module"] in g.disabled:
        raise Problem("That list isn't available.", 404)
    return t


def clean(t, data, creating, system=False):
    """Check and convert what came in. Unknown and read-only fields are ignored."""
    out = {}
    for f in t["fields"]:
        n = f["name"]
        if f.get("readonly") and not system:
            continue
        if n not in data:
            if creating and "default" in f:
                out[n] = f["default"]() if callable(f["default"]) else f["default"]
            continue
        v = data[n]
        if isinstance(v, str):
            v = v.strip()
        if v in ("", None, []):
            v = None
        elif f["type"] in ("int", "ref"):
            try:
                v = int(float(str(v).replace(",", "")))
            except ValueError:
                raise Problem(f"{f['label']} must be a whole number.")
        elif f["type"] in ("money", "num"):
            try:
                v = round(float(str(v).replace("$", "").replace(",", "")), 2)
            except ValueError:
                raise Problem(f"{f['label']} must be a number.")
        elif f["type"] == "bool":
            v = 1 if v in (True, 1, "1", "true", "True", "Yes", "yes", "Y", "y", "X", "x") else 0
        elif f["type"] == "date":
            v = to_date(v, f["label"])
        elif f["type"] == "multi":
            parts = v if isinstance(v, list) else [p.strip() for p in str(v).split(",")]
            v = ", ".join(p for p in parts if p)
        else:
            v = str(v)[:20000]
        if v is not None and f["type"] == "select" and f.get("strict", True) and v not in f["options"]:
            raise Problem(f"{f['label']} must be one of: {', '.join(f['options'])}.")
        out[n] = v
    for f in t["fields"]:
        if f.get("required") and (creating or f["name"] in out) and out.get(f["name"]) in (None, ""):
            raise Problem(f"{f['label']} is required.")
    return out


def to_date(v, label="Date"):
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(str(v), fmt).date().isoformat()
        except ValueError:
            pass
    raise Problem(f"{label} isn't a date I can read: {v}")


def labels(con, t, rows):
    """Add the readable name next to each linked record."""
    for f in t["fields"]:
        if f["type"] == "ref":
            ids = {r[f["name"]] for r in rows if r.get(f["name"])}
            names = {}
            if ids:
                rt = TABLES[f["ref"]]
                q = f"SELECT id, {rt['title']} AS t FROM {f['ref']}"
                if len(ids) < 500:
                    q += f" WHERE id IN ({','.join(map(str, ids))})"
                names = {r["id"]: r["t"] for r in con.execute(q)}
            for r in rows:
                r[f["name"] + "__label"] = names.get(r.get(f["name"]))
    return rows


def title_of(con, tname, rid):
    return db.val(con, f"SELECT {TABLES[tname]['title']} FROM {tname} WHERE id=?", (rid,))


def save(con, tname, data, rid=None, user=None, system=False):
    t = TABLES[tname]
    old = db.one(con, f"SELECT * FROM {tname} WHERE id=?", (rid,)) if rid else None
    if rid and not old:
        raise Problem("That record no longer exists.", 404)
    row = clean(t, data, not rid, system)
    for f in t["fields"]:
        if f["type"] == "ref" and row.get(f["name"]) and not db.val(con, f"SELECT 1 FROM {f['ref']} WHERE id=?", (row[f["name"]],)):
            raise Problem(f"{f['label']}: that record no longer exists.")
    if t.get("before_save"):
        t["before_save"](con, row, old)
    if rid:
        changed = {k: [old[k], v] for k, v in row.items() if old[k] != v}
        if changed:
            db.update(con, tname, rid, {k: v[1] for k, v in changed.items()})
            db.log(con, user, "changed", tname, rid, changed)
    else:
        rid = db.insert(con, tname, row)
        db.log(con, user, "added", tname, rid)
    if t.get("after_save"):
        t["after_save"](con, db.one(con, f"SELECT * FROM {tname} WHERE id=?", (rid,)), old, user)
    return rid


@bp.get("/api/t/<tname>")
@staff_only
def list_rows(tname):
    t = tdef(tname)
    with db.read() as con:
        rs = db.rows(con, f"SELECT *, {t['title']} AS _title FROM {tname} ORDER BY {t['sort']}")
        labels(con, t, rs)
        if t.get("decorate"):
            t["decorate"](con, rs)
        return jsonify(rows=rs)


@bp.get("/api/t/<tname>/<int:rid>")
@staff_only
def get_row(tname, rid):
    t = tdef(tname)
    with db.read() as con:
        r = db.one(con, f"SELECT *, {t['title']} AS _title FROM {tname} WHERE id=?", (rid,))
        if not r:
            raise Problem("That record no longer exists.", 404)
        labels(con, t, [r])
        if t.get("decorate"):
            t["decorate"](con, [r])
        related = []
        for on, ot in TABLES.items():
            if ot["module"] in g.disabled:
                continue
            for f in ot["fields"]:
                if f["type"] == "ref" and f["ref"] == tname:
                    rs = db.rows(con, f"SELECT *, {ot['title']} AS _title FROM {on} WHERE {f['name']}=? ORDER BY {ot['sort']} LIMIT 200", (rid,))
                    labels(con, ot, rs)
                    related.append(dict(table=on, field=f["name"], rows=rs))
        hist = db.rows(con, "SELECT at,user,action,detail FROM audit WHERE tname=? AND rid=? ORDER BY id DESC LIMIT 30", (tname, rid))
        return jsonify(row=r, related=related, history=hist)


@bp.post("/api/t/<tname>")
@staff_only
def create(tname):
    t = tdef(tname)
    need_write(t["module"])
    if t.get("no_create"):
        raise Problem(f"{t['plural']} are created from their own screen.")
    with db.write() as con:
        return jsonify(id=save(con, tname, request.json, None, g.user["username"]))


@bp.put("/api/t/<tname>/<int:rid>")
@staff_only
def edit(tname, rid):
    t = tdef(tname)
    need_write(t["module"])
    with db.write() as con:
        return jsonify(id=save(con, tname, request.json, rid, g.user["username"]))


@bp.delete("/api/t/<tname>/<int:rid>")
@staff_only
def remove(tname, rid):
    t = tdef(tname)
    need_write(t["module"])
    if t.get("no_delete"):
        raise Problem(t["no_delete"] if isinstance(t["no_delete"], str) else "This kind of record can't be deleted.")
    with db.write() as con:
        used = []
        for on, ot in TABLES.items():
            for f in ot["fields"]:
                if f["type"] == "ref" and f["ref"] == tname:
                    n = db.val(con, f"SELECT COUNT(*) FROM {on} WHERE {f['name']}=?", (rid,))
                    if n:
                        used.append(f"{n} {ot['plural'].lower() if n > 1 else ot['label'].lower()}")
        if used:
            raise Problem("Can't delete this because it's used by " + ", ".join(used) + ". Mark it inactive instead.")
        old = db.one(con, f"SELECT * FROM {tname} WHERE id=?", (rid,))
        if t.get("before_delete"):
            t["before_delete"](con, old)
        con.execute(f"DELETE FROM {tname} WHERE id=?", (rid,))
        db.log(con, g.user["username"], "deleted", tname, rid, old)
    return jsonify(ok=True)


def lookup(con, tname, q, limit=30):
    t = TABLES[tname]
    cols = t.get("search") or [f["name"] for f in t["fields"] if f["type"] in ("text", "phone", "email")]
    words = [w for w in re.split(r"\s+", q.strip()) if w]
    where = " AND ".join("(" + " OR ".join(f"IFNULL({c},'') LIKE ?" for c in cols) + ")" for _ in words) or "1"
    args = [f"%{w}%" for w in words for _ in cols]
    return db.rows(con, f"SELECT id, {t['title']} AS label FROM {tname} WHERE {where} ORDER BY label LIMIT {limit}", args)


@bp.get("/api/lookup/<tname>")
@staff_only
def lookup_route(tname):
    tdef(tname)
    with db.read() as con:
        return jsonify(rows=lookup(con, tname, request.args.get("q", "")))


@bp.get("/api/search")
@staff_only
def search():
    q = request.args.get("q", "")
    out = []
    if len(q.strip()) >= 2:
        with db.read() as con:
            for m in MODULES.values():
                if m["key"] in g.disabled:
                    continue
                for tn in m.get("global_search", []):
                    for r in lookup(con, tn, q, 6):
                        out.append(dict(table=tn, kind=TABLES[tn]["label"], **r))
    return jsonify(rows=out)


@bp.post("/api/import/<tname>")
@staff_only
def import_rows(tname):
    """All rows go in, or none do. Linked records are matched by name or number."""
    t = tdef(tname)
    need_write(t["module"])
    if t.get("no_create"):
        raise Problem("This list can't be imported directly.")
    rows = request.json.get("rows", [])
    if len(rows) > 20000:
        raise Problem("That's more than 20,000 rows. Split the file and import it in parts.")
    errors = []
    with db.write() as con:
        maps = {}
        for f in t["fields"]:
            if f["type"] == "ref":
                rt = TABLES[f["ref"]]
                m = {}
                for r in db.rows(con, f"SELECT id, {rt['title']} AS a, {rt.get('key', 'id')} AS k FROM {f['ref']}"):
                    m.setdefault(str(r["a"]).lower(), []).append(r["id"])
                    m.setdefault(str(r["k"]).lower(), []).append(r["id"])
                maps[f["name"]] = m
        for i, row in enumerate(rows, 2):
            try:
                for k, m in maps.items():
                    if str(row.get(k) or "").strip():
                        hit = set(m.get(str(row[k]).strip().lower(), []))
                        if len(hit) != 1:
                            raise Problem(f"{field(tname, k)['label']} \"{row[k]}\" " + ("matches more than one record" if hit else "wasn't found"))
                        row[k] = hit.pop()
                save(con, tname, row, None, g.user["username"])
            except Problem as e:
                errors.append(f"Row {i}: {e.message}")
                if len(errors) >= 25:
                    break
        if errors:
            raise Problem("Nothing was imported. Fix these rows and try again.", errors=errors)
        db.log(con, g.user["username"], "imported", tname, None, {"rows": len(rows)})
    return jsonify(count=len(rows))


def meta():
    """Everything the browser needs to draw lists and forms."""
    ts = {}
    for n, t in TABLES.items():
        if t["module"] in g.disabled:
            continue
        fs = [{k: v for k, v in f.items() if not callable(v)} for f in t["fields"]
              if not (f["type"] == "ref" and TABLES[f["ref"]]["module"] in g.disabled)]
        ts[n] = dict(name=n, label=t["label"], plural=t["plural"], module=t["module"], fields=fs, board=t.get("board"),
                     no_create=bool(t.get("no_create")), no_delete=bool(t.get("no_delete")), can_write=can_write(t["module"]))
    ms = [dict(key=m["key"], label=m["label"], nav=m.get("nav", []), js=m.get("js", False), order=m.get("order", 50))
          for m in sorted(MODULES.values(), key=lambda m: m.get("order", 50)) if m["key"] not in g.disabled]
    return ts, ms
