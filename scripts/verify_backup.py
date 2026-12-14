#!/usr/bin/env python3
"""Verify the latest SQLite backup (or a given path) with PRAGMA integrity_check."""
import glob
import os
import sqlite3
import sys

BACKUP_DIR = os.path.join(os.path.dirname(__file__), "..", "backend", "data", "backups")


def main() -> int:
    path = sys.argv[1] if len(sys.argv) > 1 else None
    if not path:
        files = sorted(glob.glob(os.path.join(BACKUP_DIR, "stock_dashboard-*.db")))
        if not files:
            print("No backup found in", BACKUP_DIR)
            return 1
        path = files[-1]
    if not os.path.isfile(path):
        print("Backup not found:", path)
        return 1
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        res = conn.execute("PRAGMA integrity_check").fetchone()
        tables = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()
    finally:
        conn.close()
    ok = bool(res and res[0] == "ok")
    print(f"backup: {path}")
    print(f"integrity: {res[0] if res else 'unknown'}")
    print(f"tables: {len(tables)}")
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
