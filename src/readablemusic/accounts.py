"""Accounts: the people who signed in with Google, the conversions each started, and the
pages each used in a day. A SQLite file, `accounts.db`, beside the jobs on the volume.

`readablemusic-accounts` is the owner's command for them, run on the server
(docs/deployment.md, "Accounts"):

    readablemusic-accounts list
    readablemusic-accounts claude EMAIL on|off
    readablemusic-accounts pages EMAIL N
    readablemusic-accounts delete EMAIL
"""

import argparse
import os
import secrets
import sqlite3
import sys
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ISRAEL = ZoneInfo("Asia/Jerusalem")  # a day's pages count from midnight to midnight there
PAGES_A_DAY = 10  # for each account, unless the owner gives it another number

SCHEMA = """
create table if not exists accounts (
    id integer primary key autoincrement,  -- never given again, so a deleted account's cookie stays void
    google text not null unique,           -- Google's number for the person ("sub")
    email text not null,
    name text not null,
    joined text not null,
    claude integer not null default 1,     -- whether Claude reads its conversions
    pages_a_day integer                    -- null: PAGES_A_DAY
);
create table if not exists jobs (
    id text primary key,
    account integer,                       -- null once the account is deleted
    started text not null,
    pages integer not null,
    name text not null,                    -- the first file uploaded, without its suffix
    day text                               -- the day its pages count on; null once given back
);
"""


@contextmanager
def database(data: Path):
    """The accounts kept in data, in one transaction."""
    data.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(data / "accounts.db", timeout=30)
    db.row_factory = sqlite3.Row
    try:
        db.execute("pragma journal_mode = wal")  # the command reads while the site writes
        db.executescript(SCHEMA)
        with db:
            yield db
    finally:
        db.close()


def session_key(data: Path) -> str:
    """The key that signs the sign-in cookie: made on the first start and kept with the
    data, so that a restart signs no one out."""
    path = data / "session.key"
    if not path.exists():
        data.mkdir(parents=True, exist_ok=True)
        path.write_text(secrets.token_hex(32), encoding="utf-8")
    return path.read_text(encoding="utf-8").strip()


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def today(at: datetime | None = None) -> str:
    """The day in Israel, now or at a time given."""
    return (at or datetime.now(timezone.utc)).astimezone(ISRAEL).date().isoformat()


def sign_in(db, google: str, email: str, name: str) -> int:
    """The number of the account Google says signed in, made if new; its email and name as Google gives them now."""
    db.execute("insert into accounts (google, email, name, joined) values (?, ?, ?, ?) "
               "on conflict (google) do update set email = excluded.email, name = excluded.name",
               (google, email, name, now()))
    return db.execute("select id from accounts where google = ?", (google,)).fetchone()["id"]


def account(db, number: int | None) -> sqlite3.Row | None:
    return db.execute("select * from accounts where id = ?", (number,)).fetchone()


def pages_a_day(found: sqlite3.Row) -> int:
    return PAGES_A_DAY if found["pages_a_day"] is None else found["pages_a_day"]


def pages_left(db, found: sqlite3.Row) -> int:
    """Of the account's pages today."""
    used = db.execute("select coalesce(sum(pages), 0) from jobs where account = ? and day = ?",
                      (found["id"], today())).fetchone()[0]
    return max(0, pages_a_day(found) - used)


def add_job(db, job: str, number: int, pages: int, name: str) -> None:
    """A conversion started, its pages counted today."""
    db.execute("insert into jobs (id, account, started, pages, name, day) values (?, ?, ?, ?, ?, ?)",
               (job, number, now(), pages, name, today()))


def job(db, job: str) -> sqlite3.Row | None:
    """None for a job made before accounts (step 27), which belongs to no one."""
    return db.execute("select * from jobs where id = ?", (job,)).fetchone()


def give_back(db, job: str) -> None:
    """The site failed the conversion: its pages no longer count."""
    db.execute("update jobs set day = null where id = ?", (job,))


def count_again(db, job: str) -> None:
    db.execute("update jobs set day = ? where id = ?", (today(), job))


def jobs_of(db, number: int) -> list[sqlite3.Row]:
    """The account's conversions, newest first."""
    return db.execute("select * from jobs where account = ? order by started desc, rowid desc", (number,)).fetchall()


def delete(db, number: int) -> int:
    """Remove the person (name, email, Google's number) and the count of their pages; their
    songs are kept, linked to no one. How many songs that is."""
    kept = db.execute("update jobs set account = null, day = null where account = ?", (number,)).rowcount
    db.execute("delete from accounts where id = ?", (number,))
    return kept


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="readablemusic-accounts", description="The site's accounts, for its owner.")
    command = parser.add_subparsers(dest="command", required=True)
    command.add_parser("list", help="every account, with its conversions and its pages left today")
    claude = command.add_parser("claude", help="whether Claude reads an account's conversions")
    claude.add_argument("email")
    claude.add_argument("state", choices=["on", "off"])
    pages = command.add_parser("pages", help=f"an account's pages a day ({PAGES_A_DAY} unless given)")
    pages.add_argument("email")
    pages.add_argument("pages", type=int)
    gone = command.add_parser("delete", help="delete an account: its name, email and Google number; "
                                             "its songs are kept, linked to no one")
    gone.add_argument("email")
    args = parser.parse_args(argv)
    data = Path(os.environ.get("READABLEMUSIC_DATA", "work/web"))  # as the web app has it

    with database(data) as db:
        if args.command == "list":
            for found in db.execute("select * from accounts order by id").fetchall():
                count = db.execute("select count(*) from jobs where account = ?", (found["id"],)).fetchone()[0]
                print(f"{found['email']}  {found['name']}  joined {found['joined'][:10]}  {count} conversions  "
                      f"{pages_left(db, found)} of {pages_a_day(found)} pages left today  "
                      f"Claude {'on' if found['claude'] else 'off'}")
            return
        matches = db.execute("select * from accounts where email = ? collate nocase", (args.email,)).fetchall()
        if len(matches) != 1:
            sys.exit(f"{len(matches) or 'No'} accounts have the email {args.email}; nothing was changed.")
        found = matches[0]
        if args.command == "claude":
            db.execute("update accounts set claude = ? where id = ?", (args.state == "on", found["id"]))
            print(f"Claude {'reads' if args.state == 'on' else 'does not read'} the conversions {found['email']} starts from now on.")
        elif args.command == "pages":
            db.execute("update accounts set pages_a_day = ? where id = ?", (args.pages, found["id"]))
            print(f"{found['email']} may convert {args.pages} pages a day.")
        else:
            kept = delete(db, found["id"])
            print(f"Deleted {found['email']}: name, email and Google number. "
                  f"Its {kept} conversions are kept, linked to no one.")
