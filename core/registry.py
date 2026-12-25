"""What a module can declare. Every screen, form, import and report is built from these."""

TABLES = {}    # table name -> definition
MODULES = {}   # module key -> MODULE dict
SETTINGS = {}  # setting key -> definition

SQL_TYPES = {"int": "INTEGER", "bool": "INTEGER", "ref": "INTEGER", "money": "REAL", "num": "REAL"}


def F(name, label, type="text", **opts):
    """One field. type: text long int num money date datetime bool select multi ref phone email.
    opts: options, ref, required, list (show in lists), readonly, default, help, section"""
    return dict(name=name, label=label, type=type, **opts)


def table(name, label, plural, fields, title="name", sort="id DESC", **opts):
    """One table. title is an SQL expression that names a record.
    opts: before_save, after_save, before_delete, no_create, no_delete, board, search"""
    return dict(name=name, label=label, plural=plural, fields=fields, title=title, sort=sort, **opts)


def add_module(mod):
    MODULES[mod["key"]] = mod
    for t in mod.get("tables", []):
        t["module"] = mod["key"]
        TABLES[t["name"]] = t
    for s in mod.get("settings", []):
        s["module"] = mod["key"]
        SETTINGS[s["key"]] = s


def field(tname, fname):
    return next((f for f in TABLES[tname]["fields"] if f["name"] == fname), None)


class Problem(Exception):
    """Raise with a plain-language message; the user sees it as written."""
    def __init__(self, message, status=400, **extra):
        super().__init__(message)
        self.message, self.status, self.extra = message, status, extra
