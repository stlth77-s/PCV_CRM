"""Updates from GitHub, and the small watcher that restarts the CRM.

An update is downloaded, tried out on a copy of the database, and only then copied in.
The files it replaces are kept in data/previous, and go back by themselves if the new version won't start.
"""
import io
import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.environ.get("PCV_DATA") or os.path.join(HERE, "data")
REPO = os.environ.get("PCV_UPDATE_REPO", "stlth77-s/PCV_CRM")
BRANCH = os.environ.get("PCV_UPDATE_BRANCH", "main")
API = os.environ.get("PCV_UPDATE_API", "https://api.github.com")  # changed only by the tests
RESTART = 42
KEEP_OUT = {"data", "venv", ".venv", ".git", "__pycache__"}
MUST_HAVE = ("server.py", "starter.py", "VERSION", "requirements.txt", "core/updater.py", "static/index.html", "static/app.js")
busy = threading.Lock()
cache = {}


class UpdateError(Exception):
    pass


def data(*p):
    return os.path.join(DATA, *p)


def read(path, default=""):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return default


def version(folder=HERE):
    return read(os.path.join(folder, "VERSION"), "0")


def key(v):
    return tuple(int(x) if x.isdigit() else 0 for x in (v.strip().split(".") + ["0", "0"])[:3])


# ---------- GitHub
class SameHostAuth(urllib.request.HTTPRedirectHandler):
    """GitHub sends downloads to another address. The access token must not follow."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new and urllib.parse.urlsplit(newurl).netloc != urllib.parse.urlsplit(req.full_url).netloc:
            new.headers.pop("Authorization", None)
        return new


def token():
    return read(data("github.token"))


def save_token(t):
    p = data("github.token")
    if not t:
        if os.path.exists(p):
            os.remove(p)
        return
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(t.strip())


def get(path, accept="application/vnd.github+json", limit=60 * 1024 * 1024, timeout=20):
    h = {"User-Agent": "pcv-crm-updater", "Accept": accept}
    if token():
        h["Authorization"] = "Bearer " + token()
    try:
        with urllib.request.build_opener(SameHostAuth).open(urllib.request.Request(API + path, headers=h), timeout=timeout) as r:
            body = r.read(limit + 1)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise UpdateError(f"GitHub can't find {REPO}. If the repository is private, add an access token below.")
        if e.code == 401:
            raise UpdateError("GitHub didn't accept the access token. Make a new one, or clear it if the repository is public.")
        if e.code in (403, 429):
            raise UpdateError("GitHub is limiting requests from this network. Try again in an hour.")
        raise UpdateError(f"GitHub answered with an error ({e.code}). Try again later.")
    except (urllib.error.URLError, OSError) as e:
        raise UpdateError(f"Can't reach GitHub from this computer ({getattr(e, 'reason', e)}).")
    if len(body) > limit:
        raise UpdateError("The download is larger than expected, so it was stopped.")
    return body


def check(force=False):
    """What GitHub has. Remembered for six hours unless someone asks again."""
    if not force and cache.get("at", 0) > time.time() - 6 * 3600:
        return cache["info"]
    c = json.loads(get(f"/repos/{REPO}/commits/{BRANCH}"))
    sha = c["sha"]
    raw = "application/vnd.github.raw+json"
    v = get(f"/repos/{REPO}/contents/VERSION?ref={sha}", raw, 100).decode().strip()
    notes = get(f"/repos/{REPO}/contents/CHANGELOG.md?ref={sha}", raw, 500000).decode("utf-8", "replace")
    info = dict(version=v, sha=sha, date=c["commit"]["committer"]["date"][:10], newer=key(v) > key(version()), notes=news(notes, version()))
    cache.update(at=time.time(), info=info)
    return info


def news(text, since):
    """The change log's entries that are newer than this copy: [{version, items}]"""
    out = []
    for block in text.split("\n## ")[1:]:
        lines = block.strip().split("\n")
        v = lines[0].split()[0] if lines[0].split() else "0"
        if key(v) > key(since):
            out.append(dict(version=v, items=[x[2:].strip() for x in lines[1:] if x.startswith("- ")]))
    return out[:20]


# ---------- installing
def program_files(folder):
    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if d not in KEEP_OUT and os.path.abspath(os.path.join(root, d)) != os.path.abspath(DATA)]
        for f in files:
            if not f.endswith((".pyc", ".new")):
                yield os.path.relpath(os.path.join(root, f), folder).replace(os.sep, "/")


def copy(src, dst, names):
    for n in names:
        a, b = os.path.join(src, *n.split("/")), os.path.join(dst, *n.split("/"))
        os.makedirs(os.path.dirname(b), exist_ok=True)
        # Written beside the old file and swapped in, so a file is never half there. No permission changes: file shares refuse those.
        shutil.copyfile(a, b + ".new")
        os.replace(b + ".new", b)


def unpack(blob, folder):
    """GitHub wraps everything in one folder. Anything that points outside it is refused."""
    names = []
    try:
        z = zipfile.ZipFile(io.BytesIO(blob))
    except zipfile.BadZipFile:
        raise UpdateError("The download was damaged. Try again.")
    with z:
        if sum(i.file_size for i in z.infolist()) > 200 * 1024 * 1024:
            raise UpdateError("The download is larger than expected, so it was stopped.")
        for i in z.infolist():
            rel = i.filename.partition("/")[2]
            if not rel or i.is_dir():
                continue
            parts = rel.split("/")
            if ".." in parts or "\\" in rel or ":" in rel or rel.startswith("/") or (i.external_attr >> 16) & 0o170000 == 0o120000:
                raise UpdateError("The download contains a file path that isn't safe, so nothing was installed.")
            if parts[0] in KEEP_OUT:
                continue
            p = os.path.join(folder, *parts)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "wb") as f:
                f.write(z.read(i))
            names.append(rel)
    missing = [m for m in MUST_HAVE if m not in names]
    if missing:
        raise UpdateError("The download is missing " + ", ".join(missing) + ", so nothing was installed.")
    return names


def writable():
    p = os.path.join(HERE, ".write-test")
    try:
        with open(p, "w") as f:
            f.write("x")
        os.remove(p)
        return True
    except OSError:
        return False


def install(sha, want):
    """Install one exact version from GitHub. Raises UpdateError with nothing changed if anything looks wrong."""
    if not busy.acquire(blocking=False):
        raise UpdateError("An update is already running.")
    try:
        if not writable():
            raise UpdateError("The CRM can't write to its own program folder. Give it permission to change that folder. On TrueNAS, use the newest truenas-app.yaml.")
        with tempfile.TemporaryDirectory(prefix="pcv-update-", ignore_cleanup_errors=True) as tmp:
            new, trial, copy_db = (os.path.join(tmp, x) for x in ("new", "trial", "db"))
            for d in (new, trial, copy_db):
                os.makedirs(d)
            names = unpack(get(f"/repos/{REPO}/zipball/{sha}", timeout=120), new)
            got = version(new)
            if got != want or key(got) <= key(version()):
                raise UpdateError(f"GitHub sent version {got}, not {want}. Check for updates again.")
            if read(os.path.join(new, "requirements.txt")) != read(os.path.join(HERE, "requirements.txt")):
                r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-r", os.path.join(new, "requirements.txt")], capture_output=True, text=True, timeout=600)
                if r.returncode:
                    raise UpdateError("This version needs a package that couldn't be installed. Nothing was changed.")
            # Dress rehearsal: this copy's own files, with the new ones on top, opening a copy of the real database.
            copy(HERE, trial, list(program_files(HERE)))
            copy(new, trial, names)
            backup(os.path.join(copy_db, "pcv.db"))
            env = {**os.environ, "PCV_DATA": copy_db, "PYTHONDONTWRITEBYTECODE": "1"}
            r = subprocess.run([sys.executable, "-c", "import server; c = server.staff_app.test_client(); assert c.get('/api/me').status_code == 200 and c.get('/').status_code == 200"],
                               cwd=trial, env=env, capture_output=True, text=True, timeout=180)
            if r.returncode:
                print("Update rehearsal failed:\n" + r.stderr[-3000:], flush=True)
                raise UpdateError(f"Version {got} didn't start with a copy of your data, so it wasn't installed. You're still on {version()}.")
            # Keep a way back, then swap the files in
            os.makedirs(data("backups"), exist_ok=True)
            backup(data("backups", f"before-{got}.db"))
            shutil.rmtree(data("previous"), ignore_errors=True)
            old = list(program_files(HERE))
            copy(HERE, data("previous"), old)
            try:
                was = json.loads(read(data("installed.json"), "[]"))
            except ValueError:
                was = []
            added = [n for n in names if n not in old]
            with open(data("update-pending.json"), "w") as f:
                json.dump(dict(version=got, was=version(), added=added), f)
            try:
                copy(new, HERE, [n for n in names if n != "VERSION"])
                # Only files an earlier update brought in are ever removed. Modules added by hand stay.
                for n in set(was) - set(names):
                    p = os.path.join(HERE, *n.split("/"))
                    if os.path.isfile(p):
                        os.remove(p)
                copy(new, HERE, ["VERSION"])
            except OSError as e:
                put_back()
                raise UpdateError(f"A file couldn't be replaced ({e.strerror}). The old version was put back.")
            with open(data("installed.json"), "w") as f:
                json.dump(names, f)
        cache.clear()
        return got
    finally:
        busy.release()


def backup(target):
    src, dst = sqlite3.connect(data("pcv.db")), sqlite3.connect(target)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def put_back():
    """Return to the files kept from before the update."""
    try:
        info = json.loads(read(data("update-pending.json"), "{}"))
    except ValueError:
        info = {}
    if os.path.exists(data("previous", "server.py")):
        copy(data("previous"), HERE, list(program_files(data("previous"))))
        for n in info.get("added", []):
            p = os.path.join(HERE, *n.split("/"))
            if os.path.isfile(p):
                os.remove(p)
    if os.path.exists(data("update-pending.json")):
        os.remove(data("update-pending.json"))
    return info


def last_result():
    try:
        return json.loads(read(data("update-result.json"), "null"))
    except ValueError:
        return None


def note(**k):
    with open(data("update-result.json"), "w") as f:
        json.dump({**k, "at": time.strftime("%Y-%m-%d %H:%M")}, f)


def settle():
    """Runs in the new version once it has been up for a bit: the update worked."""
    time.sleep(float(os.environ.get("PCV_SETTLE", 10)))
    if os.path.exists(data("update-pending.json")):
        info = json.loads(read(data("update-pending.json"), "{}"))
        os.remove(data("update-pending.json"))
        note(ok=True, version=info.get("version"), was=info.get("was"))


def restart_soon():
    threading.Timer(1.0, lambda: os._exit(RESTART)).start()


# ---------- the watcher
def watch(script):
    """Runs the CRM as a second process. Restarts it after an update, and undoes an update that won't start."""
    child = None

    def stop(*_):
        if child and child.poll() is None:
            child.terminate()
        sys.exit(0)
    signal.signal(signal.SIGTERM, stop)
    while True:
        child = subprocess.Popen([sys.executable, script], env={**os.environ, "PCV_CHILD": "1"})
        try:
            code = child.wait()
        except KeyboardInterrupt:
            try:
                child.wait(10)
            except (KeyboardInterrupt, subprocess.TimeoutExpired):
                child.kill()
            return 0
        if code == RESTART:
            print("Restarting after an update...", flush=True)
            continue
        if os.path.exists(data("update-pending.json")):
            info = put_back()
            note(ok=False, version=info.get("version"), was=info.get("was"))
            print(f"Version {info.get('version')} wouldn't start. Went back to {info.get('was')}.", flush=True)
            continue
        return code
