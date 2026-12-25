"""Run with: python tests/test_updater.py   Uses a stand-in for GitHub and a throwaway copy of the CRM."""
import http.cookiejar
import io
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
T = tempfile.mkdtemp()
APP, DATA = os.path.join(T, "app"), os.path.join(T, "data")
shutil.copytree(SRC, APP, ignore=shutil.ignore_patterns("data", "venv", ".git", "__pycache__"))
open(os.path.join(APP, "VERSION"), "w").write("1.0")
os.makedirs(os.path.join(APP, "modules", "mine"))
open(os.path.join(APP, "modules", "mine", "__init__.py"), "w").close()
open(os.path.join(APP, "modules", "mine", "module.py"), "w").write("MODULE = dict(key='mine', label='My own module', tables=[])\n")
REL, SEEN, SHA = {}, [], "a" * 40
n_ok = 0


def ok(c, what):
    global n_ok
    if not c:
        raise AssertionError(what)
    n_ok += 1


def release(ver, change=None, evil=None):
    """Build the zip GitHub would send: this source with a few files changed."""
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        ch = {"VERSION": ver, "CHANGELOG.md": f"# What's new\n\n## {ver}\n\n- Change <b>{ver}</b>\n\n## 1.0\n\n- Old\n", **(change or {})}
        for root, dirs, files in os.walk(SRC):
            dirs[:] = [d for d in dirs if d not in ("data", "venv", ".git", "__pycache__")]
            for f in files:
                rel = os.path.relpath(os.path.join(root, f), SRC).replace(os.sep, "/")
                if rel not in ch:
                    z.write(os.path.join(root, f), "repo-abc/" + rel)
        for k, v in ch.items():
            if v is not None:
                z.writestr("repo-abc/" + k, v)
        if evil:
            z.writestr("repo-abc/" + evil, "bad")
    REL.update(zip=b.getvalue(), VERSION=ver, notes=ch["CHANGELOG.md"])


class Hub(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        SEEN.append((self.headers["Host"], self.path, self.headers.get("Authorization")))
        if "/zipball/" in self.path:
            self.send_response(302)
            self.send_header("Location", f"http://localhost:{HUB}/codeload.zip")
            self.end_headers()
            return
        body = REL["zip"] if self.path == "/codeload.zip" else REL["VERSION"].encode() if "/VERSION" in self.path else REL["notes"].encode() if "/CHANGELOG" in self.path else json.dumps(
            dict(sha=SHA, commit=dict(committer=dict(date="2026-12-25T00:00:00Z")))).encode()
        self.send_response(200)
        self.end_headers()
        self.wfile.write(body)


def port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


HUB, A, B = port(), port(), port()
hub = ThreadingHTTPServer(("127.0.0.1", HUB), Hub)
threading.Thread(target=hub.serve_forever, daemon=True).start()
env = {k: v for k, v in os.environ.items() if k != "PCV_CHILD" and "proxy" not in k.lower()}
env.update(PCV_DATA=DATA, PCV_HOST="127.0.0.1", PCV_PORT=str(A), PCV_PORTAL_PORT=str(B), PCV_UPDATE_API=f"http://127.0.0.1:{HUB}", PCV_SETTLE="1", PYTHONDONTWRITEBYTECODE="1")
log = open(os.path.join(T, "log"), "w")
proc = subprocess.Popen([sys.executable, "server.py"], cwd=APP, env=env, stdout=log, stderr=log)
web = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def call(path, body=None, who=web):
    r = urllib.request.Request(f"http://127.0.0.1:{A}{path}", data=json.dumps(body).encode() if body is not None else None, headers={"X-Requested-With": "pcv", "Content-Type": "application/json"})
    try:
        with who.open(r, timeout=200) as x:
            return x.status, json.loads(x.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def up(ver=None, tries=80):
    for _ in range(tries):
        try:
            s, j = call("/api/me")
            if s == 200 and (ver is None or j.get("version") == ver):
                return j
        except OSError:
            pass
        time.sleep(.25)
    raise AssertionError(f"never saw {ver}: " + open(os.path.join(T, "log")).read()[-1500:])


F = lambda *p: os.path.join(APP, *p)
go = lambda v: call("/api/updates/install", dict(sha=SHA, version=v))
try:
    up()
    call("/api/setup", dict(username="boss", password="correct horse"))
    call("/api/t/accounts", dict(name="Keep, Me"))
    call("/api/users", dict(username="mgr", role="Manager", password="longenough1"))
    mgr = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    call("/api/login", dict(username="mgr", password="longenough1"), mgr)
    ok(call("/api/updates", who=mgr)[0] == 403 and call("/api/updates/install", dict(sha=SHA, version="1.1"), mgr)[0] == 403, "administrators only")

    release("1.0")
    ok(call("/api/updates?fresh=1")[1]["latest"]["newer"] is False, "same version is not an update")
    ok(go("1.0")[0] == 400, "never reinstalls or goes backward")

    # a good release: one file added, records and hand-made module kept
    release("1.1", {"static/extra-new.js": "//"})
    d = call("/api/updates?fresh=1")[1]
    ok(d["latest"]["newer"] and [n["version"] for n in d["latest"]["notes"]] == ["1.1"], d)
    ok(go("9.9")[0] == 400, "the version has to match what was shown")
    ok(call("/api/updates/token", dict(token="github_pat_TEST123"))[0] == 200, "token saved")
    s, j = go("1.1")
    ok(s == 200, j)
    me = up("1.1")
    ok(me["user"]["username"] == "boss", "still signed in")
    ok(any(a["name"] == "Keep, Me" for a in call("/api/t/accounts")[1]["rows"]) and os.path.exists(F("modules", "mine", "module.py")) and os.path.exists(F("static", "extra-new.js")), "records and own module kept")
    ok(os.path.exists(os.path.join(DATA, "backups", "before-1.1.db")), "backed up first")
    time.sleep(2)
    d = call("/api/updates")[1]
    ok(d["last"]["ok"] and "github_pat" not in json.dumps(d), d)
    auth = [(h, a) for h, p, a in SEEN if a]
    ok(auth and all(h.startswith("127.0.0.1") for h, a in auth), "token isn't sent on to the download address")
    call("/api/updates/token", dict(token=""))

    # a file dropped from the release goes away; the hand-made module doesn't
    release("1.2")
    ok(go("1.2")[0] == 200, "1.2")
    up("1.2")
    ok(not os.path.exists(F("static", "extra-new.js")) and os.path.exists(F("modules", "mine", "module.py")), "clean-up")
    time.sleep(2)

    # broken code is caught in the rehearsal
    release("1.3", {"modules/care/module.py": "this is not python"})
    s, j = go("1.3")
    ok(s == 400 and "didn't start" in j["error"] and up()["version"] == "1.2", j)
    # a file that tries to land outside the folder
    release("1.3", evil="../../outside.txt")
    s, j = go("1.3")
    ok(s == 400 and "isn't safe" in j["error"] and not os.path.exists(os.path.join(T, "outside.txt")), j)
    release("1.3", {"server.py": None})
    ok("missing server.py" in go("1.3")[1]["error"], "incomplete download")
    REL["zip"] = REL["zip"][:5000]
    ok("damaged" in go("1.3")[1]["error"], "cut-off download")

    # passes the rehearsal but dies when it really starts: the old version returns by itself
    src = open(F("server.py")).read()
    release("1.4", {"server.py": src.replace("    from waitress import serve\n", "    raise SystemExit('boom')\n"), "static/late.js": "//"})
    ok(go("1.4")[0] == 200, "1.4 installs")
    time.sleep(3)
    up("1.2")
    d = call("/api/updates")[1]
    ok(d["last"]["ok"] is False and d["last"]["version"] == "1.4" and not os.path.exists(F("static", "late.js")), d)
    ok(sqlite3.connect(os.path.join(DATA, "pcv.db")).execute("SELECT COUNT(*) FROM accounts").fetchone()[0] == 1, "records untouched")
    # and the next good one still installs
    release("1.5")
    ok(go("1.5")[0] == 200, "1.5")
    up("1.5")
    hub.shutdown()
    hub.server_close()
    d = call("/api/updates?fresh=1")[1]
    ok("Can't reach GitHub" in d["error"] and d["version"] == "1.5", d)
    print(f"All {n_ok} updater checks passed")
finally:
    proc.terminate()
    proc.wait(15)
    hold = [p for p in (A, B) if socket.socket().connect_ex(("127.0.0.1", p)) == 0]
    log.close()
    shutil.rmtree(T, ignore_errors=True)
ok(not hold, "stopping the CRM stops both sites")
