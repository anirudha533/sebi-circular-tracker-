import argparse
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
from xml.etree import ElementTree

import httpx

from ask_sebi import QuestionError
from search_sebi_web import fetch_sebi, is_sebi_url

FEED_URL = "https://www.sebi.gov.in/sebirss.xml"
DATABASE = Path(__file__).resolve().parent / "data" / "sebi_catalog.sqlite"
CHECK_INTERVAL_SECONDS = 3600


def connect():
    database = sqlite3.connect(DATABASE, timeout=10)
    database.execute("""
        CREATE TABLE IF NOT EXISTS circulars (
            url TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            published TEXT,
            first_seen TEXT NOT NULL
        )
    """)
    database.execute("""
        CREATE TABLE IF NOT EXISTS feed_state (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            checked_at TEXT NOT NULL
        )
    """)
    database.execute("""
        CREATE TABLE IF NOT EXISTS circular_references (
            newer_url TEXT NOT NULL,
            older_id TEXT NOT NULL,
            older_url TEXT NOT NULL,
            older_title TEXT NOT NULL,
            PRIMARY KEY (newer_url, older_id)
        )
    """)
    return database


def read_feed():
    try:
        with httpx.Client(timeout=10) as client:
            _, data = fetch_sebi(client, FEED_URL, 2 * 1024 * 1024)
        channel = ElementTree.fromstring(data).find("channel")
        if channel is None:
            raise QuestionError("The SEBI feed did not contain an RSS channel.")
    except (httpx.HTTPError, ElementTree.ParseError) as error:
        raise QuestionError("Could not read the official SEBI feed. Try again shortly.") from error

    circulars = {}
    for item in channel.findall("item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        if not title or not is_sebi_url(link):
            continue
        path = urlsplit(link).path
        if not path.startswith(("/legal/circulars/", "/legal/master-circulars/")):
            continue
        url = urlunsplit(("https", "www.sebi.gov.in", path, "", ""))
        raw_date = item.findtext("pubDate") or ""
        try:
            published = parsedate_to_datetime(raw_date).date().isoformat()
        except (TypeError, ValueError):
            try:
                published = datetime.strptime(raw_date, "%d %b, %Y %z").date().isoformat()
            except ValueError:
                published = None
        circulars[url] = (url, title, published)
    return list(circulars.values())


def catalog_snapshot():
    with closing(connect()) as db:
        rows = db.execute("""
            SELECT url, title, published FROM circulars
            ORDER BY published DESC, first_seen DESC, url DESC LIMIT 10
        """).fetchall()
        last = db.execute("SELECT checked_at FROM feed_state WHERE id = 1").fetchone()
    return rows, datetime.fromisoformat(last[0]) if last else None


def catalog_entries():
    with closing(connect()) as db:
        return db.execute("SELECT title, published, url FROM circulars").fetchall()


def saved_references(newer_url):
    with closing(connect()) as db:
        return {
            older_id: (title, url)
            for older_id, title, url in db.execute("""
                SELECT older_id, older_title, older_url FROM circular_references
                WHERE newer_url = ?
            """, (newer_url,))
        }


def save_reference(newer_url, older_id, older_title, older_url):
    with closing(connect()) as db, db:
        db.execute("""
            INSERT INTO circular_references VALUES (?, ?, ?, ?)
            ON CONFLICT(newer_url, older_id) DO UPDATE SET
                older_url = excluded.older_url, older_title = excluded.older_title
        """, (newer_url, older_id, older_url, older_title))


def sync_circulars(force=False):
    _, last_checked = catalog_snapshot()
    checked = datetime.now(timezone.utc)
    if not force and last_checked and (checked - last_checked).total_seconds() < CHECK_INTERVAL_SECONDS:
        return None

    circulars = read_feed()
    with closing(connect()) as db, db:
        inserted = db.executemany(
            "INSERT OR IGNORE INTO circulars VALUES (?, ?, ?, ?)",
            [(*circular, checked.isoformat()) for circular in circulars],
        ).rowcount
        db.execute("""
            INSERT INTO feed_state VALUES (1, ?)
            ON CONFLICT(id) DO UPDATE SET checked_at = MAX(checked_at, excluded.checked_at)
        """, (checked.isoformat(),))
    return inserted


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Import recent circular links from SEBI RSS.")
    parser.parse_args()
    try:
        inserted = sync_circulars(force=True)
    except QuestionError as error:
        parser.exit(1, f"{error}\n")
    print(f"New circulars: {inserted}")
    for url, title, published in catalog_snapshot()[0]:
        print(f"{published or 'Date unavailable'} | {title}\n{url}")
