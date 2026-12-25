"""Trailer activity: every move, plate reads from cameras (Flock or others), and trailers that sit too long.

A camera read is only kept when the plate belongs to an RV on file. Everything else is counted and dropped.
"""
import hmac
import secrets
from datetime import datetime, timedelta

from flask import Blueprint, g, jsonify, request

from core import db
from core.auth import need_admin, need_write, staff_only
from core.registry import F, Problem, table

hook = Blueprint("camera_hook", __name__)

# Different camera systems name these differently. Compared without case, dashes or underscores.
NAMES = {
    "plate": {"plate", "platenumber", "licenseplate", "licenseplatenumber", "platetext", "lpr"},
    "at": {"timestamp", "capturedat", "readat", "eventtime", "detectedat", "capturetime", "time", "createdat"},
    "camera": {"deviceid", "cameraid", "devicename", "cameraname", "networkid", "camera", "device"},
    "confidence": {"confidence", "plateconfidence", "ocrconfidence", "score"},
    "video": {"videourl", "video", "videolink", "clipurl"},
    "image": {"imageurl", "image", "imagelink", "photourl"},
}


def dig(node, want, depth=0):
    """Find the first matching value anywhere in the message."""
    if depth > 6:
        return None
    if isinstance(node, dict):
        for k, v in node.items():
            if k.lower().replace("_", "").replace("-", "") in NAMES[want]:
                if isinstance(v, (str, int, float)) and str(v).strip():
                    return str(v).strip()
                if isinstance(v, dict):
                    for kk in ("number", "text", "value", "id", "name"):
                        if isinstance(v.get(kk), (str, int)):
                            return str(v[kk])
        node = list(node.values())
    if isinstance(node, list):
        for v in node[:50]:
            r = dig(v, want, depth + 1)
            if r:
                return r
    return None


def local_time(v):
    if not v:
        return db.now()
    try:
        if str(v).replace(".", "").isdigit():
            n = float(v)
            return datetime.fromtimestamp(n / 1000 if n > 1e11 else n, db.TZ).strftime("%Y-%m-%d %H:%M:%S")
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return (d.astimezone(db.TZ) if d.tzinfo else d).strftime("%Y-%m-%d %H:%M:%S")
    except (ValueError, OSError):
        return db.now()


def record_read(con, plate, at, camera, image=None, confidence=None, sample=0, video=None):
    """Returns what happened, in a word."""
    plate = "".join(c for c in (plate or "").upper() if c.isalnum())
    if not plate:
        return "no plate"
    t = db.one(con, "SELECT * FROM trailers WHERE plate=? AND status='Active'", (plate,))
    if not t:
        db.set_setting(con, "camera_dropped", int(db.val(con, "SELECT value FROM settings WHERE key='camera_dropped'") or 0) + 1)
        return "not on file"
    cam = db.one(con, "SELECT * FROM cameras WHERE outside_id=? OR name=?", (camera, camera)) if camera else None
    when = datetime.strptime(at, "%Y-%m-%d %H:%M:%S")
    lo, hi = str(when - timedelta(minutes=10)), str(when + timedelta(minutes=10))
    if db.val(con, "SELECT 1 FROM trailer_events WHERE trailer_id=? AND source='Camera' AND at BETWEEN ? AND ? AND IFNULL(camera_id,0)=?",
              (t["id"], lo, hi, cam["id"] if cam else 0)):
        return "duplicate"
    # A trailer passing a camera with no tow or pickup on the board that day deserves a look.
    d0, d1 = str((when - timedelta(1)).date()), str((when + timedelta(1)).date())
    planned = db.val(con, "SELECT 1 FROM moves WHERE trailer_id=? AND status<>'Cancelled' AND date BETWEEN ? AND ?", (t["id"], d0, d1))
    detail, wrong = cam["name"] if cam else (camera or "Unknown camera"), False
    if cam and cam["lot_id"] and cam["direction"] == "Arriving" and t["space_id"]:
        home = db.one(con, "SELECT l.id, l.name FROM spaces s JOIN lots l ON l.id=s.lot_id WHERE s.id=?", (t["space_id"],))
        if home["id"] != cam["lot_id"]:  # came home to the wrong lot
            detail, wrong = f"{detail}. Belongs at {home['name']}.", True
    try:
        sure = float(confidence)
        sure = round(sure * 100 if sure <= 1 else sure, 1)
    except (TypeError, ValueError):
        sure = None
    db.insert(con, "trailer_events", dict(trailer_id=t["id"], at=at, source="Camera", confidence=sure, sample=sample, kind=(cam or {}).get("direction") or "Seen", camera_id=cam["id"] if cam else None,
                                          detail=detail, counts=1, unplanned=0 if planned and not wrong else 1,
                                          image=image if str(image or "").startswith("https://") else None,
                                          video=video if str(video or "").startswith("https://") else None))
    return "recorded"


@hook.post("/hooks/plate")
def plate_hook():
    with db.read() as con:
        on, key = db.setting(con, "camera_on"), db.val(con, "SELECT value FROM settings WHERE key='camera_key'")
    given = request.headers.get("X-PCV-Key") or request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
    if not key or not hmac.compare_digest(given.encode(), key.encode()):
        raise Problem("Not allowed.", 401)
    if not on:
        raise Problem("Camera reads are turned off in Settings.", 503)
    j = request.get_json(silent=True)
    items = j if isinstance(j, list) else next((j[k] for k in ("reads", "events", "alerts", "results", "data") if isinstance(j.get(k), list)), [j]) if isinstance(j, dict) else []
    out = []
    with db.write() as con:
        for it in items[:500]:
            out.append(record_read(con, dig(it, "plate"), local_time(dig(it, "at")), dig(it, "camera"), dig(it, "image"), dig(it, "confidence"), video=dig(it, "video")))
    return jsonify(results=out)


def register(bp):
    @bp.get("/api/activity")
    @staff_only
    def activity():
        from modules.care.module import overview
        with db.write() as con:
            # California's plate-reader law expects a record of who looked at the data.
            db.log(con, g.user["username"], "viewed activity", "trailer_events")
            keep = db.setting(con, "camera_keep_days")
            con.execute("DELETE FROM trailer_events WHERE source='Camera' AND at<?", (str(db.today() - timedelta(keep)),))
        with db.read() as con:
            rs = db.rows(con, """SELECT e.*, t.year, t.make, t.model, t.kind rvkind, t.plate, a.name owner, c.name camera FROM trailer_events e JOIN trailers t ON t.id=e.trailer_id
                                 JOIN accounts a ON a.id=t.account_id LEFT JOIN cameras c ON c.id=e.camera_id ORDER BY e.at DESC LIMIT 300""")
            return jsonify(events=rs, rvs=overview(con, "care" not in g.disabled, True), on=db.setting(con, "camera_on"), cameras=db.val(con, "SELECT COUNT(*) FROM cameras"),
                           dropped=int(db.val(con, "SELECT value FROM settings WHERE key='camera_dropped'") or 0),
                           limits=[db.setting(con, k) for k in ("idle_watch", "idle_alert", "idle_serious")])

    @bp.get("/api/cameras/board")
    @staff_only
    def camera_board():
        """Every camera with its counts, and the reads of the last 60 days."""
        t = db.today()
        with db.write() as con:
            db.log(con, g.user["username"], "viewed camera reads", "trailer_events")
        with db.read() as con:
            q = f"SUM(e.at>='{t - timedelta(6)}') week, SUM(e.at>='{t - timedelta(29)}') month, SUM(e.at>='{t}') today, MAX(e.at) last"
            cams = db.rows(con, f"""SELECT c.id, c.name, c.direction, c.status, c.feed, c.outside_id, c.lot_id, l.name lot, {q} FROM cameras c LEFT JOIN lots l ON l.id=c.lot_id
                                    LEFT JOIN trailer_events e ON e.camera_id=c.id AND e.source='Camera' GROUP BY c.id ORDER BY l.sort, c.name DESC""")
            reads = db.rows(con, """SELECT e.id, e.trailer_id, e.at, e.kind, e.detail, e.camera_id, e.unplanned, e.reviewed, e.notes, e.confidence, e.seen_as, e.sample, e.image, e.video, c.name camera,
                                    t.year, t.make, t.model, t.kind rvkind, t.plate, a.name owner, c.lot_id FROM trailer_events e JOIN trailers t ON t.id=e.trailer_id
                                    JOIN accounts a ON a.id=t.account_id LEFT JOIN cameras c ON c.id=e.camera_id WHERE e.source='Camera' AND e.at>=? ORDER BY e.at DESC LIMIT 4000""", (str(t - timedelta(59)),))
            return jsonify(cameras=cams, reads=reads, on=db.setting(con, "camera_on"), sample=db.val(con, "SELECT COUNT(*) FROM trailer_events WHERE sample=1"),
                           can_sample=bool(db.val(con, "SELECT 1 FROM trailers WHERE plate LIKE 'SMP%' LIMIT 1")))

    @bp.get("/api/activity/rv/<int:tid>")
    @staff_only
    def rv_history(tid):
        with db.read() as con:
            return jsonify(rows=db.rows(con, """SELECT e.id, e.at, e.source, e.kind, e.detail, e.unplanned, e.reviewed, e.counts, e.confidence, e.seen_as, e.sample, e.image, e.video, e.notes, e.camera_id, c.name camera
                FROM trailer_events e LEFT JOIN cameras c ON c.id=e.camera_id WHERE e.trailer_id=? ORDER BY e.at DESC LIMIT 1000""", (tid,)))

    @bp.post("/api/activity/sample")
    @staff_only
    def sample_reads():
        need_admin()
        from . import sample
        with db.write() as con:
            r = sample.load(con) if request.json.get("on") else dict(removed=sample.remove(con))
            db.log(con, g.user["username"], "loaded sample camera reads" if request.json.get("on") else "removed sample camera reads", "trailer_events", None, r)
        return jsonify(r)

    @bp.post("/api/activity/look")
    @staff_only
    def look():
        """Someone walked by and checked it. This doesn't count as the RV being used."""
        need_write("activity")
        with db.write() as con:
            t = db.val(con, "SELECT id FROM trailers WHERE id=?", (request.json.get("trailer_id"),))
            if not t:
                raise Problem("Pick an RV.")
            db.insert(con, "trailer_events", dict(trailer_id=t, at=db.now(), source="Staff", kind="Inspected", detail=(request.json.get("note") or "")[:500], counts=0))
        return jsonify(ok=True)

    @bp.post("/api/activity/test-read")
    @staff_only
    def test_read():
        need_admin()
        with db.write() as con:
            return jsonify(result=record_read(con, request.json.get("plate"), db.now(), request.json.get("camera"), sample=1))

    @bp.post("/api/activity/key")
    @staff_only
    def new_key():
        need_admin()
        k = secrets.token_urlsafe(32)
        with db.write() as con:
            db.set_setting(con, "camera_key", k)
            db.log(con, g.user["username"], "made a new camera key")
        return jsonify(key=k)


MODULE = dict(
    key="activity", label="Trailer activity", order=70, requires=["storage", "care"], write=["Front desk", "Storage yard"], js=True,
    tables=[
        table("cameras", "Camera", "Cameras", [
            F("name", "Name", required=True, list=True), F("outside_id", "Camera ID in Flock", list=True, help="Exactly as the camera system sends it"),
            F("lot_id", "Storage lot", "ref", ref="lots", list=True),
            F("direction", "A read here means", "select", options=["Arriving", "Leaving", "Seen"], default="Seen", list=True),
            F("status", "Status", "select", options=["Planned", "Live", "Offline", "Sample"], default="Planned", list=True),
            F("feed", "Live view link", help="From the camera system, starting with https://"), F("notes", "Notes", "long"),
        ], sort="name"),
        table("trailer_events", "Activity", "Activity log", [
            F("at", "When", "datetime", readonly=True, list=True), F("trailer_id", "RV", "ref", ref="trailers", readonly=True, list=True),
            F("source", "From", "select", options=["Camera", "Tow board", "Staff"], readonly=True, list=True), F("kind", "What", readonly=True, list=True),
            F("detail", "Detail", readonly=True, list=True), F("camera_id", "Camera", "ref", ref="cameras", readonly=True),
            F("counts", "Counts as use", "bool", readonly=True), F("unplanned", "Not on the tow board", "bool", readonly=True, list=True),
            F("seen_as", "What the camera saw", readonly=True), F("confidence", "Plate match %", "num", readonly=True),
            F("image", "Photo link", readonly=True), F("video", "Video link", readonly=True), F("sample", "Made-up sample", "bool", readonly=True), F("reviewed", "Reviewed", "bool", list=True), F("notes", "Review note", list=True),
        ], title="kind || ' ' || at", sort="at DESC", no_create=True, no_delete="The activity log can't be deleted by hand."),
    ],
    settings=[
        dict(key="idle_watch", label="Watch after sitting this many days", type="int", default=120),
        dict(key="idle_alert", label="Contact the owner after", type="int", default=240),
        dict(key="idle_serious", label="Serious after", type="int", default=365),
        dict(key="camera_on", label="Accept plate reads from cameras", type="bool", default=False),
        dict(key="camera_keep_days", label="Delete camera reads after this many days", type="int", default=730,
             help="Has to be longer than the sitting limits, or a trailer's last read disappears early"),
    ],
    nav=[
        dict(group="Trailer care", label="Activity tracker", page="p/activity"),
        dict(group="Trailer care", label="Camera reads", page="p/cameras"),
        dict(group="Trailer care", label="Camera feeds", page="p/feeds"),
        dict(group="Setup", label="Camera list", page="t/cameras"),
    ],
)
