"""Pismo Coast Village CRM server.

Runs two sites from one database:
  staff CRM       http://<this computer>:8790   keep this on the office network
  online booking  http://<this computer>:8791   the only one that should ever face the internet
"""
import importlib
import io
import os
import secrets
import sqlite3
import sys
import threading
from datetime import timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

if __name__ == "__main__" and not os.environ.get("PCV_CHILD"):
    from core.updater import watch
    sys.exit(watch(os.path.abspath(__file__)))

from flask import Blueprint, Flask, Response, g, jsonify, request, send_file, send_from_directory, session  # noqa: E402

from core import auth, crud, db, looks, updater  # noqa: E402
from core.registry import MODULES, SETTINGS, TABLES, Problem, add_module  # noqa: E402

VERSION = updater.version()
REGISTER = {}

SETTINGS["resort_name"] = dict(key="resort_name", label="Name shown on screens and printouts", type="text", default="Pismo Coast Village RV Resort", module="core")
SETTINGS["resort_phone"] = dict(key="resort_phone", label="Reservations phone", type="text", default="(888) 782-3224", module="core")


def load_modules():
    folder = os.path.join(HERE, "modules")
    for name in sorted(os.listdir(folder)):
        if os.path.exists(os.path.join(folder, name, "module.py")) and name not in MODULES:
            m = importlib.import_module(f"modules.{name}.module")
            add_module(m.MODULE)
            REGISTER[name] = m
    for m in MODULES.values():
        for r in m.get("requires", []):
            if r not in MODULES:
                raise SystemExit(f"Module '{m['key']}' needs the '{r}' module, which isn't in the modules folder.")
    db.migrate()
    with db.write() as con:
        looks.migrate(con)
        for m in MODULES.values():
            if m.get("migrate"):
                m["migrate"](con)


def disabled_now(con):
    off = {k for k in (db.val(con, "SELECT value FROM settings WHERE key='modules_off'") or "").split(",") if k}
    grew = True
    while grew:  # anything that needs a module that's off is off too
        grew = {m["key"] for m in MODULES.values() if set(m.get("requires", [])) & off} - off
        off |= grew
    return off


def secret(name):
    p = os.path.join(db.DATA_DIR, name)
    os.makedirs(db.DATA_DIR, exist_ok=True)
    if not os.path.exists(p):
        with open(p, "w") as f:
            f.write(secrets.token_hex(32))
        os.chmod(p, 0o600) if os.name != "nt" else None
    return open(p).read().strip()


def common(app):
    """Settings both sites share."""
    app.config.update(MAX_CONTENT_LENGTH=20 * 1024 * 1024, SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                      SESSION_COOKIE_SECURE=os.environ.get("PCV_HTTPS") == "1", PERMANENT_SESSION_LIFETIME=timedelta(hours=12))
    if os.environ.get("PCV_PROXY") == "1":
        from werkzeug.middleware.proxy_fix import ProxyFix
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)

    @app.errorhandler(Problem)
    def problem(e):
        return jsonify(error=e.message, **e.extra), e.status

    @app.errorhandler(404)
    def missing(e):
        return jsonify(error="That page doesn't exist."), 404

    @app.errorhandler(413)
    def big(e):
        return jsonify(error="That file is too large."), 413

    @app.errorhandler(Exception)
    def crash(e):
        code = getattr(e, "code", None)
        if code and code < 500:
            return jsonify(error="The request couldn't be read."), code
        app.logger.exception("Unexpected error")
        return jsonify(error="Something went wrong on the server. Nothing was saved."), 500

    @app.before_request
    def start():
        with db.read() as con:
            g.disabled = disabled_now(con)
        # Browsers can't send this header from another site, which blocks forged requests.
        if request.method not in ("GET", "HEAD", "OPTIONS") and not request.path.startswith("/hooks/") and request.headers.get("X-Requested-With") != "pcv":
            raise Problem("Request blocked.", 403)
        if request.blueprint in MODULES and request.blueprint in g.disabled:
            raise Problem("That module is turned off.", 404)

    @app.after_request
    def headers(r):
        r.headers["X-Content-Type-Options"] = "nosniff"
        r.headers["X-Frame-Options"] = "DENY"
        r.headers["Referrer-Policy"] = "same-origin"
        r.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: https:; media-src 'self' blob: https:; frame-ancestors 'none'"
        r.headers.setdefault("Cache-Control", "no-store" if request.path.startswith("/api") else "no-cache")
        return r


def make_staff_app():
    app = Flask("pcv_staff", static_folder=os.path.join(HERE, "static"), static_url_path="/static")
    app.secret_key = secret("staff.key")
    app.config["SESSION_COOKIE_NAME"] = "pcv_staff"
    common(app)
    app.before_request(auth.load_user)
    app.register_blueprint(crud.bp)
    for key, m in REGISTER.items():
        if hasattr(m, "register"):
            bp = Blueprint(key, m.__name__)
            m.register(bp)
            app.register_blueprint(bp)
    api = Blueprint("system", __name__)

    @api.get("/")
    def home():
        return send_from_directory(app.static_folder, "index.html")

    @api.get("/modules/<key>/ui.js")
    def module_js(key):
        if key not in MODULES:
            raise Problem("No such module.", 404)
        return send_from_directory(os.path.join(HERE, "modules", key), "ui.js")

    @api.get("/api/me")
    def me():
        with db.read() as con:
            fresh = not db.val(con, "SELECT 1 FROM users LIMIT 1")
            name = db.setting(con, "resort_name")
            every, mine = looks.in_use(con, 0), looks.in_use(con, g.user["id"]) if g.user else {}
        if not g.user:
            return jsonify(user=None, first_run=fresh, resort=name, look=dict(colors=every["colors"]))
        ts, ms = crud.meta()
        return jsonify(user=g.user, tables=ts, modules=ms, resort=name, look={k: mine.get(k) or every[k] for k in looks.KINDS}, version=VERSION, today=db.today().isoformat(), manager=auth.is_manager(),
                       portal_port=int(os.environ.get("PCV_PORTAL_PORT", 8791)))

    @api.post("/api/setup")
    def setup():
        j = request.json
        if len(j.get("password", "")) < 10:
            raise Problem("Use a password of at least 10 characters.")
        if not (j.get("username") or "").strip():
            raise Problem("Enter a user name.")
        with db.write() as con:
            if db.val(con, "SELECT 1 FROM users LIMIT 1"):
                raise Problem("This CRM is already set up.", 403)
            con.execute("INSERT INTO users(username,name,role,pw,created_at) VALUES(?,?,?,?,?)",
                        (j["username"].strip(), j.get("name") or j["username"], "Admin", auth.hash_pw(j["password"]), db.now()))
            import starter
            starter.basics(con)
            if j.get("sample"):
                starter.sample(con)
            u = db.one(con, "SELECT * FROM users")
        auth.sign_in(u)
        return jsonify(ok=True)

    @api.post("/api/login")
    def login():
        j = request.json
        name = (j.get("username") or "").strip()
        with db.read() as con:
            u = db.one(con, "SELECT * FROM users WHERE username=? AND active=1", (name,))
        if not auth.check_login("staff:" + name.lower(), u and u["pw"], j.get("password")):
            raise Problem("That user name and password don't match.", 401)
        auth.sign_in(u)
        return jsonify(ok=True)

    @api.post("/api/logout")
    def logout():
        session.clear()
        return jsonify(ok=True)

    @api.post("/api/password")
    @auth.staff_only
    def password():
        j = request.json
        with db.read() as con:
            u = db.one(con, "SELECT * FROM users WHERE id=?", (g.user["id"],))
        if not auth.check_login("staff:" + u["username"].lower(), u["pw"], j.get("old")):
            raise Problem("Your current password isn't right.")
        if len(j.get("new", "")) < 10:
            raise Problem("Use a password of at least 10 characters.")
        with db.write() as con:
            con.execute("UPDATE users SET pw=? WHERE id=?", (auth.hash_pw(j["new"]), u["id"]))
            auth.sign_in(db.one(con, "SELECT * FROM users WHERE id=?", (u["id"],)))
        return jsonify(ok=True)

    @api.get("/api/users")
    @auth.staff_only
    def users():
        auth.need_admin()
        with db.read() as con:
            return jsonify(rows=db.rows(con, "SELECT id,username,name,role,active FROM users ORDER BY username"), roles=auth.ROLES)

    @api.post("/api/users")
    @auth.staff_only
    def save_user():
        auth.need_admin()
        j = request.json
        if j.get("role") not in auth.ROLES or not (j.get("username") or "").strip():
            raise Problem("Enter a user name and pick a role.")
        if (not j.get("id") or j.get("password")) and len(j.get("password") or "") < 10:
            raise Problem("Use a password of at least 10 characters.")
        with db.write() as con:
            try:
                if j.get("id"):
                    con.execute("UPDATE users SET username=?,name=?,role=?,active=? WHERE id=?", (j["username"].strip(), j.get("name"), j["role"], int(bool(j.get("active"))), j["id"]))
                    if j.get("password"):
                        con.execute("UPDATE users SET pw=? WHERE id=?", (auth.hash_pw(j["password"]), j["id"]))
                else:
                    con.execute("INSERT INTO users(username,name,role,pw,created_at) VALUES(?,?,?,?,?)", (j["username"].strip(), j.get("name"), j["role"], auth.hash_pw(j["password"]), db.now()))
            except sqlite3.IntegrityError:
                raise Problem("That user name is taken.")
            if not db.val(con, "SELECT 1 FROM users WHERE role='Admin' AND active=1"):
                raise Problem("There has to be at least one active administrator.")
            db.log(con, g.user["username"], "saved user", "users", j.get("id"), {"username": j["username"], "role": j["role"]})
        return jsonify(ok=True)

    @api.get("/api/settings")
    @auth.staff_only
    def get_settings():
        auth.need_manager()
        with db.read() as con:
            off = {k for k in (db.val(con, "SELECT value FROM settings WHERE key='modules_off'") or "").split(",") if k}
            return jsonify(settings=[{**s, "value": db.setting(con, k), "group": MODULES[s["module"]]["label"] if s["module"] in MODULES else "General"} for k, s in SETTINGS.items()],
                           modules=[dict(key=m["key"], label=m["label"], on=m["key"] not in off, live=m["key"] not in g.disabled,
                                         requires=[MODULES[r]["label"] for r in m.get("requires", [])]) for m in sorted(MODULES.values(), key=lambda m: m.get("order", 50))])

    @api.post("/api/settings")
    @auth.staff_only
    def put_settings():
        auth.need_manager()
        j = request.json
        with db.write() as con:
            for k, v in (j.get("settings") or {}).items():
                s = SETTINGS.get(k)
                if not s:
                    continue
                if s["type"] in ("int", "num", "money"):
                    try:
                        v = (int if s["type"] == "int" else float)(v)
                    except (TypeError, ValueError):
                        raise Problem(f"{s['label']} must be a number.")
                    if v < 0:
                        raise Problem(f"{s['label']} can't be negative.")
                if k == "benefit_year_start":
                    try:
                        import datetime
                        datetime.datetime.strptime(v, "%m-%d")
                    except ValueError:
                        raise Problem("Benefit year start should look like 01-01 or 10-01.")
                if k == "open_dates":
                    import re
                    for line in str(v).replace("\n", ",").split(","):
                        if line.strip() and not re.fullmatch(r"\d{4}-\d{2}=\d{4}-\d{2}-\d{2}", line.strip()):
                            raise Problem("Opening dates should look like 2027-07=2027-01-02, one per line.")
                old = db.setting(con, k)
                if old != v:
                    db.set_setting(con, k, v)
                    db.log(con, g.user["username"], "changed setting", "settings", None, {s["label"]: [old, v]})
            if "modules_off" in j:
                auth.need_admin()
                db.set_setting(con, "modules_off", ",".join(k for k in j["modules_off"] if k in MODULES and k != "contacts"))
        return jsonify(ok=True)

    @api.get("/api/updates")
    @auth.staff_only
    def updates():
        auth.need_admin()
        out = dict(version=VERSION, repo=updater.REPO, token=bool(updater.token()), last=updater.last_result(), latest=None, error=None)
        try:
            out["latest"] = updater.check(request.args.get("fresh") == "1")
        except (updater.UpdateError, ValueError, KeyError) as e:
            out["error"] = str(e) if isinstance(e, updater.UpdateError) else "GitHub sent an answer the CRM couldn't read."
        return jsonify(out)

    @api.post("/api/updates/install")
    @auth.staff_only
    def install_update():
        auth.need_admin()
        import re
        sha, want = str(request.json.get("sha") or ""), str(request.json.get("version") or "")
        if not re.fullmatch(r"[0-9a-f]{40}", sha):
            raise Problem("Check for updates first.")
        if not os.environ.get("PCV_CHILD"):
            raise Problem("Start the CRM with start.bat or 'python server.py' to use updates.")
        with db.write() as con:
            db.log(con, g.user["username"], "started update", "settings", None, {"from": VERSION, "to": want})
        try:
            updater.install(sha, want)
        except updater.UpdateError as e:
            raise Problem(str(e))
        updater.restart_soon()
        return jsonify(ok=True)

    @api.post("/api/updates/token")
    @auth.staff_only
    def update_token():
        auth.need_admin()
        t = str(request.json.get("token") or "").strip()
        if t and (len(t) > 300 or not t.replace("_", "").isalnum()):
            raise Problem("That doesn't look like a GitHub access token.")
        updater.save_token(t)
        updater.cache.clear()
        with db.write() as con:
            db.log(con, g.user["username"], "saved GitHub token" if t else "removed GitHub token")
        return jsonify(ok=True)

    @api.get("/api/audit")
    @auth.staff_only
    def audit():
        auth.need_manager()
        with db.read() as con:
            return jsonify(rows=db.rows(con, "SELECT * FROM audit ORDER BY id DESC LIMIT 500"))

    @api.get("/api/backup")
    @auth.staff_only
    def backup():
        auth.need_admin()
        tmp = os.path.join(db.DATA_DIR, "download.tmp")
        make_backup(tmp)
        with open(tmp, "rb") as f:
            data = f.read()
        os.remove(tmp)
        return send_file(io.BytesIO(data), as_attachment=True, download_name=f"pcv-backup-{db.today()}.db")

    looks.register(api)
    app.register_blueprint(api)
    return app


def make_portal_app():
    """Only the booking page and the camera address. Nothing from the staff side is reachable here."""
    app = Flask("pcv_portal", static_folder=None)
    app.secret_key = secret("portal.key")
    app.config["SESSION_COOKIE_NAME"] = "pcv_guest"
    common(app)
    app.config["MAX_CONTENT_LENGTH"] = 512 * 1024
    from modules.online.module import portal
    from modules.activity.module import hook
    app.register_blueprint(portal)
    app.register_blueprint(hook)

    @app.get("/")
    def page():
        return send_from_directory(os.path.join(HERE, "static"), "book.html")

    @app.get("/static/<name>")
    def files(name):
        if name not in ("book.js", "book.css", "sitemap.js", "site-map.webp", "logo.svg", "icon.svg"):
            raise Problem("Not found.", 404)
        return send_from_directory(os.path.join(HERE, "static"), name)
    return app


def make_backup(target):
    src, dst = db.connect(), sqlite3.connect(target)
    src.backup(dst)
    dst.close()
    src.close()


def nightly():
    """One backup a day, newest 30 kept."""
    folder = os.path.join(db.DATA_DIR, "backups")
    os.makedirs(folder, exist_ok=True)
    while True:
        try:
            p = os.path.join(folder, f"pcv-{db.today()}.db")
            if not os.path.exists(p):
                make_backup(p + ".part")
                os.replace(p + ".part", p)
                for old in sorted(f for f in os.listdir(folder) if f.startswith("pcv-") and f.endswith(".db"))[:-30]:
                    os.remove(os.path.join(folder, old))
        except Exception as e:  # a failed backup must not stop the server
            print("Backup failed:", e, flush=True)
        threading.Event().wait(3600)


load_modules()
staff_app = make_staff_app()
portal_app = make_portal_app()

if __name__ == "__main__":
    from waitress import serve
    host, a, b = os.environ.get("PCV_HOST", "0.0.0.0"), int(os.environ.get("PCV_PORT", 8790)), int(os.environ.get("PCV_PORTAL_PORT", 8791))
    threading.Thread(target=nightly, daemon=True).start()
    threading.Thread(target=updater.settle, daemon=True).start()
    threading.Thread(target=serve, args=(portal_app,), kwargs=dict(host=host, port=b, threads=8), daemon=True).start()
    print(f"\n  Pismo Coast Village CRM {VERSION} is running\n  Staff:          http://localhost:{a}\n  Online booking: http://localhost:{b}\n  Data folder:    {db.DATA_DIR}\n", flush=True)
    serve(staff_app, host=host, port=a, threads=12)
