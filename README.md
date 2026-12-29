# Pismo Coast Village CRM

A modular CRM for an RV resort: people, shares, prime calendar, reservations, online booking, storage lots, tows, trailer care and trailer activity. Python (Flask) with a SQLite database and plain HTML/JavaScript screens. No outside services are needed.

## Start it

**Windows:** on this GitHub page choose Code > Download ZIP and unzip it. Install Python 3.10 or newer, then double-click `start.bat`.

**TrueNAS:** paste `truenas-app.yaml` into Apps > Install via YAML. It downloads the CRM from here by itself.

**Anything else:** `pip install -r requirements.txt`, then `python server.py`.

The first screen asks you to make the administrator login. Tick the sample-data box to try it with made-up people. For real use, leave it unticked: you get the seven storage lots, 400 sites, rates and a draft calendar, and no people. To start over, stop the CRM and delete the `data` folder.

| Address | Who it's for |
|---|---|
| `http://<computer>:8790` | Staff. Keep this on the office network. |
| `http://<computer>:8791` | Guests and shareholders. The only one to put on the internet. |

**Forgot the user name or password?** On Windows, double-click `reset-login.bat` in the CRM folder. On TrueNAS, open the app's Shell and run `python /app/reset_login.py`. It lists the user names and sets a new password without touching anything else.

## Before going live: confirm these

Everything here is changed on screen under **Settings and rules**, **Rates**, **Sites** or **Prime calendar**.

| Item | Starts as | Where it came from |
|---|---|---|
| Free nights per share | 25 prime, 20 non-prime | Annual report, fiscal 2026 |
| Shareholder sites per night | 225 at most | Annual report |
| Nightly rates | $126 prime, $111 non-prime | visitpcv.com. These are *starting* rates, so any site-type surcharges go in each site's "Added per night". |
| Taxes | 11% + 1.5% + 2% | visitpcv.com |
| Refund rule | 10 days' notice, $10 fee | visitpcv.com |
| Storage lots and unit counts | 7 lots, 2,100 spaces | Annual report |
| **Space numbers and rows** | Made up (rows of 25 or 30) | Replace with the real layout |
| Site lengths | 24, 28, 30, 35, 40 or 42+ ft, site by site | The resort's site map. On the 39 sites marked 42 ft or more, a longer RV needs a manager's OK until you enter the exact length under Sites. |
| **Sites 1-26, 14-night limit** | On | An unofficial guide |
| **2 non-prime nights per prime night traded** | On | An old shareholder forum post. Set 0 to turn it off. |
| **Benefit year** | Starts January 1 | Assumed |
| **Storage price per foot** | $66 + $1.65 a foot over 28 ft | Worked back from an unofficial guide's 28 ft and 42 ft prices |
| **Tow fee** | $0 | Not published |
| **Tire ages** | Watch at 5 years, replace at 6 | Common guidance; set your own |
| **2027 calendar** | Built from the 2026 pattern, draft | The Board sets the real one |

## What isn't built yet

- **Card payments online.** A guest's request holds the site for 24 hours and the office takes payment. Never type card numbers into the CRM. A payment company's hosted page can be added as a module.
- **Automatic emails and texts.** Lists can be exported, and owner addresses copied for a mailing.
- **A live Flock connection.** See below.

## Flock cameras

The receiving end is ready and off by default.

1. Ask Flock whether the resort's plan includes API access or webhooks, and for the message format.
2. In **Activity tracker**, make a camera key.
3. Add each camera under **Cameras** with the ID Flock sends, its lot, and whether a read there means arriving or leaving.
4. Point the webhook at `https://<booking address>/hooks/plate` with the key in a header named `X-PCV-Key` (or as a Bearer token).
5. Turn on **Accept plate reads from cameras** in Settings.

The reader looks for common names for the plate, time and camera, but it hasn't been tested against real Flock messages. If Flock signs messages its own way or nests them differently, change `modules/activity/module.py`.

**Sample cameras.** A database made with the sample box ticked comes with an entrance and an exit camera at each lot, one at the resort entrance, and two years of made-up reads and pictures. They're marked as samples everywhere, only ever attach to the made-up RVs (plates starting SMP), and come off with **Remove sample reads** on the Camera reads page.

**Sample photos and video** are drawn in the browser by `static/camview.js`, not filmed, and say SAMPLE on them. Flock's plate readers are reported to take still photos only; live and recorded video come from a separate video camera (its Condor line). For in/out video like the demo, plan on a plate reader and a video camera at each gate, and ask Flock for current products and prices. When a real read arrives with `https` photo or video links, they show in the same place. A camera's **Live view link** opens its feed from the Camera feeds page.

A read counts as movement, resets the sitting clock, and raises an alert if no tow or pickup was planned within a day or the RV came home to the wrong lot. Alerts stay until someone marks them reviewed. Plates that don't belong to an RV on file are never saved. A trailer's plate is on the back, so aim cameras to catch it.

California regulates plate readers (Civil Code 1798.90.5 and following), including a posted usage and privacy policy and access records. The CRM logs who opens the activity page. Have the resort's attorney review the rest before cameras go live.

## Putting online booking on the internet

Forward only port 8791, and only behind HTTPS (a reverse proxy or tunnel). Set `PCV_PROXY=1` when a proxy is in front. If staff also use HTTPS, set `PCV_HTTPS=1`. Then turn on **Take online bookings** in Settings, and set a PIN on each shareholder's page.

## Backups

One a day goes in `data/backups`, and 30 are kept. Administrators can also download one from Settings. Copy them to another machine: a backup on the same disk doesn't survive that disk. To restore, stop the CRM, replace `data/pcv.db` with the backup, and delete any `pcv.db-wal` and `pcv.db-shm` files.

## The site map

**Site map** shows every site for any dates. Click one to see who's there or to reserve it. The new-reservation form and the online booking page can pick from the same map. The picture is `static/site-map.webp`; the clickable outlines are in `static/sitemap.js`. If the resort redraws its map, both need updating.

## Site and lot maintenance, and site rules

**Grounds > Sites and lots** shows open problems on the map and by storage lot. Front desk and Storage yard logins can report and work them. Mark a site problem "Can't be fixed" and a manager gets an **Add to site rules** button.

A rule set to "Block the booking" takes the site off the list for guests and front desk staff when the RV breaks it. Managers still see the site, marked, and can book it with a reason. If the RV's type or slide-outs aren't known, staff are told to ask, and online guests aren't offered the site. Only managers can add, change or remove rules.

A rule can cover one site or a block: tick site lengths, type site numbers like `1-20, 45`, or both, and list any exceptions. A block by length follows the site records, so a site whose length is changed joins or leaves it by itself.

RVs already in the database have no slide-outs recorded until someone fills them in.

## Colors and side menu

Both are under the gear and preview on the real screen as you change them. **Use for me** changes only your login, on any computer. Managers can **Use for everyone**, which is what people see until they pick their own; everyone's colors also show on the sign-in screen. The online booking page keeps its own colors.

In the side menu, each heading can stay open, fold up, or be a flyout, and a flyout can also sit among the pages under a heading. Hiding a page only takes it out of the menu; use **Settings and rules > Modules** or a person's role to really turn something off. Pages added by later updates appear under their usual heading.

## The logo

`static/logo.svg` is the resort's white logo, used in the menu, sign-in screen, online booking page and (in black) printouts. `static/icon.svg` is the browser tab icon. Replace either file to change it, and keep the logo white so it shows on the dark background.

## Updating

Click the gear in the top bar, then **Updates**. A dot on the gear means a new version is ready. Only administrators can install one.

What happens: the CRM downloads the new version from this repository, opens it with a copy of your database to be sure it starts, backs up your records to `data/backups`, swaps the files and restarts. If the new version won't start, the old one comes back by itself. Records and modules you added yourself are kept. Program files you edited are replaced; the last version's files stay in `data/previous`.

The CRM's computer needs to reach `api.github.com` and `codeload.github.com`, and the CRM has to be able to write to its own folder. If this repository is private, add a read-only token on the Updates page. Anyone who can push to this repository can change what runs on your server, so keep that GitHub account protected with two-factor sign-in.

**From a version before 1.4**, do it by hand once: stop the CRM, copy the new files over the old ones, and start it again. Leave the `data` folder alone, because it holds every record. On TrueNAS, edit the app and paste in the new `truenas-app.yaml`; your records carry over.

**To publish a new version:** raise the number in `VERSION`, describe it at the top of `CHANGELOG.md`, and push to `main`.

## Adding a module

Each folder in `modules` is one module. Drop in a new folder and restart; its lists, forms, search, import, reports and history appear by themselves.

```python
# modules/lost_found/module.py
from core.registry import F, table

MODULE = dict(
    key="lost_found", label="Lost and found", order=75, write=["Front desk"], requires=["contacts"],
    tables=[table("lost_items", "Item", "Lost and found", [
        F("name", "Item", required=True, list=True),
        F("found_on", "Found on", "date", list=True),
        F("account_id", "Belongs to", "ref", ref="accounts", list=True),
        F("status", "Status", "select", options=["Holding", "Returned"], default="Holding", list=True),
    ], board=dict(field="status", cards=["account_id", "found_on"]))],
    nav=[dict(group="Desk", label="Lost and found", page="t/lost_items")],
)
```

Add an empty `__init__.py`. For a custom screen, set `js=True` and add `ui.js` with `PCV.page("name", fn)`. Managers can turn modules off in Settings without losing data. New fields are added to the database at the next start.

## Tests

`python tests/test_rules.py` runs 291 checks on a throwaway database. `python tests/test_updater.py` runs 23 more on the updater.
