#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import argparse
import glob
import io
import os
import shutil
import sqlite3
import sys
from datetime import datetime
from ftplib import FTP

import appinfo
from sfo.sfo import SfoFile

try:
    from tqdm import tqdm
except ImportError:  # progress bars are optional
    tqdm = None

DB_REMOTE_DIR = "/system_data/priv/mms/"
APP_DIR = "/user/app/"
META_DIR = "/system_data/priv/appmeta/"
DEFAULT_SIZE = 10000000

# Fixed timestamps carried over from the original row template.
TS_A = "2018-07-27 15:06:46.822"
TS_B = "2018-07-27 15:06:46.802"
TS_C = "2018-07-27 15:06:46.757"

# Columns added by newer firmware (freePsPlusContent .. gatingEntitlementJson).
EXTRA_COLS = ("0", "0", "0", "0", "0", None)

# ---------- output helpers ----------

if os.name == "nt":
    os.system("")  # enables ANSI escapes in the Windows console
USE_COLOR = sys.stdout.isatty() and "NO_COLOR" not in os.environ


def c(text, code):
    return "\033[%sm%s\033[0m" % (code, text) if USE_COLOR else str(text)


def green(t): return c(t, "32")
def yellow(t): return c(t, "33")
def red(t): return c(t, "31")
def bold(t): return c(t, "1")
def dim(t): return c(t, "2")


def progress(iterable, desc, total=None):
    if tqdm is None:
        return iterable
    return tqdm(iterable, desc=desc, total=total, unit="game", leave=False)


def human(n):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return "%.1f %s" % (n, unit) if unit != "B" else "%d B" % n
        n /= 1024.0


# ---------- data ----------

NAMES = {}  # titleid -> game name


def tag(game_id):
    """'CUSA00006 [Game Name]' when the name is known."""
    name = NAMES.get(game_id)
    return "%s [%s]" % (game_id, name) if name else game_id


class CUSA:
    def __init__(self, sfo=None, size=DEFAULT_SIZE, is_usable=False, error=None):
        self.sfo = sfo
        self.size = size
        self.is_usable = is_usable
        self.error = error


class Stats:
    def __init__(self):
        self.added = []
        self.skipped = []   # (id, reason)
        self.removed = []
        self.repaired = []  # game ids with fixed rows
        self.repair_lines = []

    def summary(self, dry_run):
        print("\n" + bold("=== Summary%s ===" % (" (dry run)" if dry_run else "")))
        print("  %s %d added   %s" % (green("+"), len(self.added), dim(", ".join(tag(g) for g in self.added))))
        print("  %s %d removed %s" % (yellow("-"), len(self.removed), dim(", ".join(tag(g) for g in self.removed))))
        print("  %s %d repaired %s" % (green("~"), len(self.repaired), dim(", ".join(tag(g) for g in self.repaired))))
        for line in self.repair_lines:
            print("      %s" % line)
        print("  %s %d skipped" % (red("!"), len(self.skipped)))
        for gid, why in self.skipped:
            print("      %s: %s" % (red(tag(gid)), why))


def build_row(cusa):
    """One tbl_appbrowse_* row (47 columns), same layout as the original template."""
    s = cusa.sfo
    return (
        s["TITLE_ID"], s["CONTENT_ID"], s["TITLE"], "/user/appmeta/%s" % s["TITLE_ID"],
        TS_A, "0", "0", "5", "1", "100", "0", "151", "5", "1", "gd", "0", "0", "0", "0",
        None, None, None, str(cusa.size), TS_B, "0", "game", None, "0", "0",
        None, None, None, None, None, None, None, None,
        "0", None, None, None, None, None, "0", "0", None, TS_C,
    )


# ---------- FTP ----------

def fetch_game_info(ftp, cache, game_id):
    if game_id in cache:
        return cache[game_id]
    cusa = CUSA()
    try:
        buf = io.BytesIO()
        ftp.cwd(META_DIR + game_id + "/")
        ftp.retrbinary("RETR param.sfo", buf.write)
        buf.seek(0)
        cusa.sfo = SfoFile.from_reader(buf)
        cusa.size = ftp.size("%s%s/app.pkg" % (APP_DIR, game_id)) or DEFAULT_SIZE
        cusa.is_usable = True
        NAMES[game_id] = cusa.sfo["TITLE"]
    except Exception as e:  # ftplib errors, bad SFO, missing keys
        cusa.error = str(e) or e.__class__.__name__
    cache[game_id] = cusa
    return cusa


def list_installed(ftp):
    ids = set()
    for name in ftp.nlst(APP_DIR):
        name = name.rstrip("/").split("/")[-1]
        if name.startswith("CUSA"):
            ids.add(name)
    return sorted(ids)


def download_db(ftp, path):
    ftp.cwd(DB_REMOTE_DIR)
    try:
        total = ftp.size("app.db")
    except Exception:
        total = None
    bar = tqdm(total=total, unit="B", unit_scale=True, desc="Download app.db", leave=False) if tqdm else None
    with open(path, "wb") as f:
        def write(chunk):
            f.write(chunk)
            if bar:
                bar.update(len(chunk))
        ftp.retrbinary("RETR app.db", write)
    if bar:
        bar.close()


def upload_db(ftp, path):
    ftp.cwd(DB_REMOTE_DIR)
    total = os.path.getsize(path)
    bar = tqdm(total=total, unit="B", unit_scale=True, desc="Upload app.db", leave=False) if tqdm else None
    with open(path, "rb") as f:
        ftp.storbinary("STOR app.db", f, callback=(lambda b: bar.update(len(b))) if bar else None)
    if bar:
        bar.close()


def confirm(msg, assume_yes):
    if assume_yes:
        return True
    return input("%s [y/N] " % msg).strip().lower() in ("y", "yes")


# ---------- features ----------

def sync_missing(ftp, cur, tables, installed, cache, stats):
    id_select = " UNION ".join("SELECT ? AS titleid" for _ in installed)
    for tbl in tables:
        cur.execute(
            "SELECT T.titleid FROM (%s) T WHERE T.titleid NOT IN (SELECT titleid FROM %s)" % (id_select, tbl),
            installed,
        )
        missing = [r[0] for r in cur.fetchall()]
        rows = []
        for game_id in progress(missing, "Registering in %s" % tbl, len(missing)):
            cusa = fetch_game_info(ftp, cache, game_id)
            if cusa.is_usable:
                rows.append(build_row(cusa))
                if game_id not in stats.added:
                    stats.added.append(game_id)
            elif (game_id, cusa.error) not in stats.skipped:
                stats.skipped.append((game_id, cusa.error))
        if rows:
            ncols = len(cur.execute("PRAGMA table_info(%s)" % tbl).fetchall())
            if ncols < len(rows[0]):
                raise SystemExit(red("%s has %d columns, expected at least %d; unsupported firmware layout."
                                     % (tbl, ncols, len(rows[0]))))
            rows = [r + (EXTRA_COLS + (None,) * ncols)[:ncols - len(r)] for r in rows]
            cur.executemany("INSERT INTO %s VALUES (%s)" % (tbl, ",".join("?" * ncols)), rows)

    union = " UNION ".join("SELECT titleid FROM %s" % t for t in tables)
    cur.execute(
        "SELECT DISTINCT T.titleid FROM (%s) T WHERE T.titleid LIKE 'CUSA%%' "
        "AND T.titleid NOT IN (SELECT DISTINCT titleid FROM tbl_appinfo)" % union
    )
    missing = [r[0] for r in cur.fetchall()]
    for game_id in progress(missing, "Filling tbl_appinfo", len(missing)):
        cusa = fetch_game_info(ftp, cache, game_id)
        if cusa.is_usable:
            items = appinfo.get_pseudo_appinfo(cusa.sfo, cusa.size)
            cur.executemany(
                "INSERT INTO tbl_appinfo (titleid, key, val) VALUES (?, ?, ?)",
                [(game_id, k, v) for k, v in items.items()],
            )
            if game_id not in stats.added:
                stats.added.append(game_id)
        elif (game_id, cusa.error) not in stats.skipped:
            stats.skipped.append((game_id, cusa.error))


def repair_rows(ftp, cur, tables, installed, cache, stats, assume_yes, dry_run):
    """Fix existing-but-broken rows (wrong/blank title, bad metadata path, hidden, size 0)
    and add missing tbl_appinfo keys. Healthy rows and existing values are left alone."""
    plans = []  # (tbl, game_id, {column: new value})
    for gid in installed:
        cusa = fetch_game_info(ftp, cache, gid)
        if not cusa.is_usable:
            continue
        want_name, want_cid = cusa.sfo["TITLE"], cusa.sfo["CONTENT_ID"]
        for tbl in tables:
            cur.execute("SELECT titleName, contentId, metaDataPath, visible, contentSize "
                        "FROM %s WHERE titleId = ?" % tbl, (gid,))
            for name, cid, meta, visible, size in cur.fetchall():
                fixes = {}
                if name != want_name:
                    fixes["titleName"] = want_name
                if cid != want_cid:
                    fixes["contentId"] = want_cid
                if not meta:
                    fixes["metaDataPath"] = "/user/appmeta/%s" % gid
                if visible == 0:
                    fixes["visible"] = 1
                if not size:
                    fixes["contentSize"] = str(cusa.size)
                if fixes:
                    plans.append((tbl, gid, fixes))

    if plans and not dry_run and not confirm("Apply %d row repair(s)?" % len(plans), assume_yes):
        print("Row repair skipped.")
        plans = []

    for tbl, gid, fixes in plans:
        cols = sorted(fixes)
        cur.execute("UPDATE %s SET %s WHERE titleId = ?" % (tbl, ", ".join("%s = ?" % c for c in cols)),
                    [fixes[c] for c in cols] + [gid])
        stats.repair_lines.append("%s %s: %s" % (tag(gid), tbl, ", ".join("%s=%r" % (c, fixes[c]) for c in cols)))
        if gid not in stats.repaired:
            stats.repaired.append(gid)

    info_plans = []  # (game_id, [(titleid, key, val), ...])
    for gid in installed:
        cusa = cache.get(gid)
        if not cusa or not cusa.is_usable:
            continue
        cur.execute("SELECT DISTINCT key FROM tbl_appinfo WHERE titleid = ?", (gid,))
        have = set(r[0] for r in cur.fetchall())
        items = appinfo.get_pseudo_appinfo(cusa.sfo, cusa.size)
        missing = [(gid, k, v) for k, v in items.items() if k not in have]
        if missing:
            info_plans.append((gid, missing))

    if info_plans and not dry_run and not confirm("Add missing tbl_appinfo keys for %d game(s)?" % len(info_plans), assume_yes):
        info_plans = []

    for gid, missing in info_plans:
        cur.executemany("INSERT INTO tbl_appinfo (titleid, key, val) VALUES (?, ?, ?)", missing)
        stats.repair_lines.append("%s tbl_appinfo: +%d missing key(s)" % (tag(gid), len(missing)))
        if gid not in stats.repaired:
            stats.repaired.append(gid)


def bust_ghosts(cur, tables, installed, stats, assume_yes, dry_run):
    """Remove DB entries for CUSA games that are no longer installed."""
    ph = ",".join("?" * len(installed))
    ghosts = set()
    for tbl in tables:
        cur.execute("SELECT DISTINCT titleid FROM %s WHERE titleid LIKE 'CUSA%%' AND titleid NOT IN (%s)" % (tbl, ph), installed)
        ghosts.update(r[0] for r in cur.fetchall())
    cur.execute("SELECT DISTINCT titleid FROM tbl_appinfo WHERE titleid LIKE 'CUSA%%' AND titleid NOT IN (%s)" % ph, installed)
    ghosts.update(r[0] for r in cur.fetchall())

    if not ghosts:
        print(green("No ghost entries."))
        return
    ghosts = sorted(ghosts)
    print(yellow("Ghost entries (in DB, not installed): %s" % ", ".join(tag(g) for g in ghosts)))
    if not dry_run and not confirm("Delete these from app.db?", assume_yes):
        print("Ghost removal skipped.")
        return
    for tbl in tables + ["tbl_appinfo"]:
        cur.executemany("DELETE FROM %s WHERE titleid = ?" % tbl, [(g,) for g in ghosts])
    stats.removed.extend(ghosts)


def disk_report(ftp, installed, cache):
    rows = []
    for gid in progress(installed, "Measuring games", len(installed)):
        cusa = fetch_game_info(ftp, cache, gid)
        title = cusa.sfo["TITLE"] if cusa.is_usable else "?"
        try:
            size = ftp.size("%s%s/app.pkg" % (APP_DIR, gid)) or 0
        except Exception:
            size = cusa.size if cusa.is_usable else 0
        rows.append((size, gid, title))
    rows.sort(reverse=True)
    total = sum(r[0] for r in rows) or 1
    print("\n" + bold("=== Disk report (app.pkg sizes) ==="))
    for size, gid, title in rows:
        bar = "#" * int(20 * size / total)
        print("  %-10s %9s  %-20s %s" % (gid, human(size), green(bar), title))
    print("  %s %s across %d game(s)" % (bold("Total:"), human(total if rows else 0), len(rows)))
    print(dim("  (free space is not exposed over FTP)"))


def do_restore(ftp, args):
    if args.restore == "latest":
        found = sorted(glob.glob(os.path.join(args.workdir, "app.db.*.bak")))
        if not found:
            sys.exit(red("No backups in %s" % args.workdir))
        src = found[-1]
    else:
        src = args.restore
        if not os.path.isfile(src):
            sys.exit(red("Backup not found: %s" % src))
    print("Restoring %s" % bold(src))
    if not confirm("This overwrites app.db on the PS4. Continue?", args.yes):
        sys.exit("Aborted.")
    # Safety copy of what is on the console right now.
    pre = os.path.join(args.workdir, "app.db.%s.pre-restore.bak" % datetime.now().strftime("%Y%m%d-%H%M%S"))
    download_db(ftp, pre)
    print("Current console DB saved: %s" % pre)
    upload_db(ftp, src)
    print(green("Restored."))


# ---------- main ----------

def main():
    p = argparse.ArgumentParser(description="Re-register installed PS4 games in app.db")
    p.add_argument("PS4_IP", help="PS4 ftp ip address")
    p.add_argument("--port", type=int, default=2121)
    p.add_argument("--dry-run", action="store_true", help="show changes, do not upload")
    p.add_argument("--workdir", default="tmp", help="local scratch/backup folder")
    p.add_argument("--clean", action="store_true", help="remove ghost entries (games no longer installed)")
    p.add_argument("--rebuild", action="store_true", help="repair broken rows and missing appinfo keys")
    p.add_argument("--report", action="store_true", help="print disk usage report")
    p.add_argument("--restore", nargs="?", const="latest", metavar="FILE",
                   help="upload a backup (default: latest) instead of syncing")
    p.add_argument("-y", "--yes", action="store_true", help="do not ask for confirmation")
    args = p.parse_args()

    os.makedirs(args.workdir, exist_ok=True)
    app_db = os.path.join(args.workdir, "app.db")
    backup = os.path.join(args.workdir, "app.db.%s.bak" % datetime.now().strftime("%Y%m%d-%H%M%S"))
    cache, stats = {}, Stats()

    with FTP() as ftp:
        ftp.connect(args.PS4_IP, args.port, timeout=30)
        ftp.login()

        if args.restore:
            do_restore(ftp, args)
            return

        installed = list_installed(ftp)
        if not installed:
            sys.exit(red("No CUSA folders in %s, nothing to do." % APP_DIR))

        download_db(ftp, app_db)
        shutil.copy2(app_db, backup)
        print("Backup saved: %s" % backup)

        conn = sqlite3.connect(app_db)
        try:
            cur = conn.cursor()
            cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'tbl_appbrowse_%'")
            tables = [r[0] for r in cur.fetchall()]
            if not tables:
                sys.exit(red("No tbl_appbrowse_* tables found; unexpected app.db."))

            # Known names: DB first, then param.sfo for anything not registered yet.
            for tbl in tables:
                for gid, name in cur.execute("SELECT titleId, titleName FROM %s" % tbl):
                    if name:
                        NAMES.setdefault(gid, name)
            for gid in installed:
                if gid not in NAMES:
                    fetch_game_info(ftp, cache, gid)
            print("Installed games:")
            for gid in installed:
                print("  " + tag(gid))

            sync_missing(ftp, cur, tables, installed, cache, stats)
            if args.rebuild:
                repair_rows(ftp, cur, tables, installed, cache, stats, args.yes, args.dry_run)
            if args.clean:
                bust_ghosts(cur, tables, installed, stats, args.yes, args.dry_run)

            changed = bool(stats.added or stats.removed or stats.repaired)
            if args.dry_run or not changed:
                conn.rollback()
            else:
                conn.commit()
        finally:
            conn.close()

        if args.report:
            disk_report(ftp, installed, cache)

        stats.summary(args.dry_run)
        if args.dry_run:
            print(yellow("Dry run: nothing uploaded."))
        elif not changed:
            print(green("Nothing to change, nothing uploaded."))
        else:
            upload_db(ftp, app_db)
            print(green("Uploaded app.db.") + " Original kept at %s" % backup)


if __name__ == "__main__":
    main()
