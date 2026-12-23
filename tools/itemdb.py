import argparse
import email.utils
import os
import sqlite3
import time
import urllib.error
import urllib.request
from pathlib import Path

URL = "https://gblaku.github.io/wow-forever-kb/wow_forever.db"
DB = Path(__file__).resolve().parent.parent / "data" / "wow_forever.db"
UA = "wfkit-tools/0.1"
MIN_AGE = 20 * 3600


def build(path):
    try:
        return dict(sqlite3.connect(f"file:{path}?mode=ro", uri=True).execute("select key, value from meta"))
    except sqlite3.Error:
        return {}


def refresh(path=DB, force=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    headers = {"User-Agent": UA}
    if path.exists():
        age = time.time() - path.stat().st_mtime
        if age < MIN_AGE and not force:
            print(f"item database is {age / 3600:.1f} h old, keeping it")
            return False
        if not force:
            headers["If-Modified-Since"] = email.utils.formatdate(path.stat().st_mtime, usegmt=True)
    req = urllib.request.Request(URL, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            body = r.read()
    except urllib.error.HTTPError as e:
        if e.code == 304:
            path.touch()
            print("item database unchanged upstream")
            return False
        raise
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(body)
    meta = build(tmp)
    if "build" not in meta:
        tmp.unlink()
        raise SystemExit("download is not an item database, kept the old one")
    old = build(path).get("build") if path.exists() else None
    os.replace(tmp, path)
    print(f"item database updated, client build {meta['build']}" + (f" (was {old})" if old and old != meta["build"] else "")
          + f", {len(body) / 1e6:.1f} MB")
    return True


def main():
    p = argparse.ArgumentParser(description="Download the wow-forever-kb item database, at most once a day")
    p.add_argument("--force", action="store_true", help="download even if the local copy is fresh")
    p.add_argument("--db", type=Path, default=DB)
    a = p.parse_args()
    refresh(a.db, a.force)


if __name__ == "__main__":
    main()
