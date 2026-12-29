"""Forgot the staff user name or password? Run this on the computer the CRM is installed on. The CRM can stay running.

  Windows   double-click reset-login.bat
  TrueNAS   Apps > pcvcrm > Shell, then:  python /app/reset_login.py

It lists the user names and lets you set a new password. Nothing else in the CRM changes.
Uses only what comes with Python, so it also works on copies older than this file.
"""
import getpass
import hashlib
import os
import secrets
import sqlite3
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(globals().get("__file__") or os.path.join(os.getcwd(), "x")))


def find():
    for d in (os.environ.get("PCV_DATA"), os.path.join(HERE, "data"), os.path.join(os.getcwd(), "data"), "/data"):
        if d and os.path.isfile(os.path.join(d, "pcv.db")):
            return os.path.join(d, "pcv.db")
    sys.exit("Can't find the CRM's data (pcv.db). Run this from the folder the CRM is in.")


def hashed(pw):
    salt = secrets.token_hex(8)
    return f"pbkdf2:sha256:600000${salt}${hashlib.pbkdf2_hmac('sha256', pw.encode(), salt.encode(), 600000).hex()}"


def main():
    con = sqlite3.connect(find(), timeout=20)
    users = con.execute("SELECT id, username, name, role, active FROM users ORDER BY role<>'Admin', username").fetchall()
    if not users:
        sys.exit("No logins have been made yet. Open the CRM and it will ask you to make the first one.")
    print("\nLogins in this CRM:\n")
    for i, (_, user, name, role, active) in enumerate(users, 1):
        print(f"  {i}. {user}   ({name or user}, {role}{'' if active else ', turned off'})")
    pick = input("\nNumber to reset [1]: ").strip() or "1"
    if not pick.isdigit() or not 1 <= int(pick) <= len(users):
        sys.exit("That number isn't on the list. Nothing was changed.")
    uid, old, _, _, _ = users[int(pick) - 1]
    user = input(f"User name (press Enter to keep {old}): ").strip() or old
    print("\nThe password won't show while you type it. That's normal.")
    while True:
        pw = getpass.getpass("New password, at least 10 characters: ")
        if len(pw) < 10:
            print("Too short. Try again.")
        elif getpass.getpass("Type it again: ") != pw:
            print("Those didn't match. Try again.")
        else:
            break
    try:
        with con:
            con.execute("UPDATE users SET username=?, pw=?, active=1 WHERE id=?", (user, hashed(pw), uid))
            con.execute("DELETE FROM attempts")
            con.execute("INSERT INTO audit(at,user,action,tname,rid,detail) VALUES(?,?,?,?,?,?)",
                        (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "system", "reset a login on the server", "users", uid, ""))
    except sqlite3.IntegrityError:
        sys.exit("Another login already has that user name. Nothing was changed.")
    print(f"\nDone. Sign in with user name: {user}\n")


try:
    main()
except (KeyboardInterrupt, EOFError):
    print("\nStopped. Nothing was changed.")
