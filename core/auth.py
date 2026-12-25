"""Staff logins, roles and the sign-in limiter."""
import hashlib
import time
from functools import wraps

from flask import g, session
from werkzeug.security import check_password_hash, generate_password_hash

from . import db
from .registry import MODULES, Problem

ROLES = ["Admin", "Manager", "Front desk", "Storage yard", "Read only"]


def mark(pw):
    return hashlib.sha256(pw.encode()).hexdigest()[:16]


def load_user():
    g.user = None
    uid = session.get("uid")
    if uid:
        with db.read() as con:
            u = db.one(con, "SELECT id,username,name,role,pw FROM users WHERE id=? AND active=1", (uid,))
            # A changed password signs out every other browser.
            if u and mark(u.pop("pw")) == session.get("mark"):
                g.user = u


def staff_only(fn):
    @wraps(fn)
    def inner(*a, **k):
        if not g.get("user"):
            raise Problem("Please sign in.", 401)
        return fn(*a, **k)
    return inner


def is_manager():
    return bool(g.get("user")) and g.user["role"] in ("Admin", "Manager")


def need_manager():
    if not is_manager():
        raise Problem("Only a manager or administrator can do that.", 403)


def need_admin():
    if not g.get("user") or g.user["role"] != "Admin":
        raise Problem("Only an administrator can do that.", 403)


def can_write(module):
    return is_manager() or bool(g.get("user") and g.user["role"] in MODULES[module].get("write", []))


def need_write(module):
    if not can_write(module):
        raise Problem("Your login can view this but not change it.", 403)


def hash_pw(pw):
    # pbkdf2 works in every Python build, including ones without scrypt
    return generate_password_hash(pw, "pbkdf2:sha256:600000")


def check_login(who, stored, given, limit=6, minutes=15):
    """Slow down guessing: after a few misses that name is locked for a while."""
    with db.write() as con:
        con.execute("DELETE FROM attempts WHERE at<?", (time.time() - minutes * 60,))
        n = db.val(con, "SELECT COUNT(*) FROM attempts WHERE who=?", (who,))
    if n >= limit:
        raise Problem(f"Too many tries. Wait {minutes} minutes and try again.", 429)
    ok = check_password_hash(stored or hash_dummy, given or "")
    if not ok or not stored:
        with db.write() as con:
            con.execute("INSERT INTO attempts VALUES(?,?)", (who, time.time()))
        return False
    with db.write() as con:
        con.execute("DELETE FROM attempts WHERE who=?", (who,))
    return True


hash_dummy = hash_pw("not-a-real-password")


def sign_in(u):
    session.clear()
    session["uid"] = u["id"]
    session["mark"] = mark(u["pw"])
    session.permanent = True
