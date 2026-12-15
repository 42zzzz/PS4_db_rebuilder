# PS4_db_rebuilder

The PS4's built-in database rebuilder tends to drop installed games from the home screen. This script adds them back into `app.db` over FTP.

## Requirements
- Python 3
- `tqdm` for progress bars (optional): `pip install tqdm`
- `sfo/` and `appinfo.py` from this folder

## How to use
1) Start the FTP server on the PS4 (port 2121).
2) Check what would change first:
   `python fix_db.py PS4_IP --dry-run --clean`
3) If it looks right, run it without `--dry-run`:
   `python fix_db.py PS4_IP`
4) Log out of the PS4 user without closing the browser, then log back in.

## Options
- `--dry-run` show changes, upload nothing
- `--clean` remove entries for games that are no longer installed (asks first, `-y` skips the prompt)
- `--rebuild` repair broken entries (wrong/blank title, hidden, size 0) and add missing appinfo keys; healthy entries are left alone
- `--report` print a size table of installed games
- `--restore [FILE]` upload a backup (default: newest in `tmp/`)
- `--port N` FTP port (default 2121)
- `--workdir DIR` where the database and backups go (default `tmp/`)
- `-y` don't ask for confirmation

## Backups
Every run saves `tmp/app.db.<time>.bak` before changing anything. To undo, run `python fix_db.py PS4_IP --restore`.
