"""Color schemes and side menu layouts: each person's own, everyone's default, and a shared library."""
import json
import re

from flask import g, jsonify, request

from . import auth, db
from .registry import Problem

KINDS = ("colors", "menu")
COLORS = ("bg card ink soft line mute side side2 sideink sidehead sideon accent onaccent prime primebg non nonbg free paid "
          "ok okbg warn warnbg bad badbg watch watchbg fwarn fbad fwatch").split()


def text(v, most=60):
    return re.sub(r"[\x00-\x1f]", " ", str(v or "")).strip()[:most]


def clean_colors(b):
    c = b.get("c") if isinstance(b, dict) else None
    if not isinstance(c, dict):
        raise Problem("That isn't a color scheme.")
    out = {}
    for k in COLORS:
        v = str(c.get(k) or "")
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", v):
            raise Problem(f"The scheme is missing a color ({k}).")
        out[k] = v.lower()
    return dict(name=text(b.get("name")) or "Custom", dark=bool(b.get("dark")), c=out)


def clean_items(items, depth=0):
    out = []
    for i in items if isinstance(items, list) else []:
        if not isinstance(i, dict):
            continue
        label = text(i.get("label"))
        if isinstance(i.get("items"), list):
            if depth == 0:
                out.append(dict(label=label or "More", items=clean_items(i["items"], 1)))
        elif i.get("url"):
            url = str(i["url"]).strip()[:500]
            if not re.match(r"https?://[^\s\"'<>]+$", url):
                raise Problem("Web links have to start with http:// or https://.")
            out.append(dict(label=label or url[:60], url=url))
        elif re.fullmatch(r"portal|[ptb]/[\w?=&%./ +-]{1,150}", str(i.get("page") or "")):
            out.append(dict(page=i["page"], **({"label": label} if label else {})))
    return out


def clean_menu(b):
    gs = b.get("groups") if isinstance(b, dict) else None
    if not isinstance(gs, list) or not gs:
        raise Problem("That isn't a side menu layout.")
    pick = lambda k, ok: b.get(k) if b.get(k) in ok else ok[0]
    out = dict(name=text(b.get("name")) or "Custom", open=pick("open", ("hover", "click")), width=pick("width", ("normal", "narrow", "wide")),
               space=pick("space", ("roomy", "tight")), hidden=[str(p)[:160] for p in b.get("hidden") or [] if isinstance(p, str)][:200],
               groups=[dict(name=text(x.get("name")), style=x.get("style") if x.get("style") in ("folds", "flyout") else "open", items=clean_items(x.get("items")))
                       for x in gs[:40] if isinstance(x, dict)])
    if len(json.dumps(out)) > 60000:
        raise Problem("That menu is too large to save.")
    return out


def clean(kind, body):
    if kind not in KINDS:
        raise Problem("Unknown kind of look.")
    return (clean_colors if kind == "colors" else clean_menu)(body)


def migrate(con):
    con.execute("CREATE TABLE IF NOT EXISTS looks (id INTEGER PRIMARY KEY, kind TEXT, name TEXT, body TEXT, made_by TEXT, updated_at TEXT)")
    # user_id 0 is everyone's default
    con.execute("CREATE TABLE IF NOT EXISTS look_use (user_id INTEGER, kind TEXT, body TEXT, PRIMARY KEY(user_id, kind))")


def in_use(con, uid):
    r = {k: v for k, v in con.execute("SELECT kind, body FROM look_use WHERE user_id=?", (uid,))}
    return {k: json.loads(r[k]) if k in r else None for k in KINDS}


def register(api):
    @api.get("/api/looks")
    @auth.staff_only
    def looks():
        with db.read() as con:
            saved = db.rows(con, "SELECT * FROM looks ORDER BY name COLLATE NOCASE")
            for s in saved:
                s["body"] = json.loads(s["body"])
                s["can_delete"] = auth.is_manager() or s["made_by"] == g.user["username"]
            return jsonify(saved=saved, mine=in_use(con, g.user["id"]), everyone=in_use(con, 0))

    @api.post("/api/looks/use")
    @auth.staff_only
    def use():
        """A body puts it to use; no body goes back to everyone's default, or to the built-in look."""
        j = request.json
        kind, everyone = j.get("kind"), j.get("who") == "everyone"
        if kind not in KINDS:
            raise Problem("Unknown kind of look.")
        if everyone:
            auth.need_manager()
        uid = 0 if everyone else g.user["id"]
        body = clean(kind, j["body"]) if j.get("body") else None
        with db.write() as con:
            con.execute("DELETE FROM look_use WHERE user_id=? AND kind=?", (uid, kind))
            if body:
                con.execute("INSERT INTO look_use VALUES(?,?,?)", (uid, kind, json.dumps(body)))
            if everyone:
                db.log(con, g.user["username"], f"set everyone's {'colors' if kind == 'colors' else 'side menu'}", "settings", None, {"to": body["name"] if body else "built-in"})
        return jsonify(ok=True)

    @api.post("/api/looks")
    @auth.staff_only
    def save():
        if g.user["role"] == "Read only":
            raise Problem("Your login can view this but not change it.", 403)
        j = request.json
        name = text(j.get("name"))
        if not name:
            raise Problem("Give it a name.")
        body = clean(j.get("kind"), {**(j.get("body") or {}), "name": name})
        with db.write() as con:
            old = db.one(con, "SELECT * FROM looks WHERE kind=? AND name=? COLLATE NOCASE", (j["kind"], name))
            if old and not (auth.is_manager() or old["made_by"] == g.user["username"]):
                raise Problem(f"{old['made_by']} already has one named {name}. Pick another name.")
            if old:
                con.execute("UPDATE looks SET body=?, updated_at=? WHERE id=?", (json.dumps(body), db.now(), old["id"]))
            else:
                if db.val(con, "SELECT COUNT(*) FROM looks") >= 300:
                    raise Problem("The library is full. Delete some first.")
                con.execute("INSERT INTO looks(kind,name,body,made_by,updated_at) VALUES(?,?,?,?,?)", (j["kind"], name, json.dumps(body), g.user["username"], db.now()))
        return jsonify(ok=True, body=body)

    @api.delete("/api/looks/<int:lid>")
    @auth.staff_only
    def delete(lid):
        with db.write() as con:
            old = db.one(con, "SELECT * FROM looks WHERE id=?", (lid,))
            if old and not (auth.is_manager() or old["made_by"] == g.user["username"]):
                raise Problem("Only a manager or the person who made it can delete this.", 403)
            con.execute("DELETE FROM looks WHERE id=?", (lid,))
        return jsonify(ok=True)
