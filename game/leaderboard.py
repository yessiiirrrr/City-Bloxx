"""Local high-score table stored in SQLite (no Tk)."""
import sqlite3
from contextlib import closing
import sys
from pathlib import Path

# As an .exe the scores live next to it, so they survive between runs
# (the folder the exe unpacks into is thrown away on exit).
_HOME = (Path(sys.executable).parent if getattr(sys, "frozen", False)
         else Path(__file__).resolve().parent.parent)
DB_PATH = _HOME / "leaderboard.db"


class Leaderboard:
    def __init__(self, path=DB_PATH):
        self.path = path
        self._run("""CREATE TABLE IF NOT EXISTS scores (
                         id    INTEGER PRIMARY KEY AUTOINCREMENT,
                         mode  TEXT    NOT NULL,
                         name  TEXT    NOT NULL,
                         score INTEGER NOT NULL,
                         date  TEXT    NOT NULL DEFAULT (date('now', 'localtime')))""")

    def _run(self, sql, args=()):
        """Run one statement; returns (rows, new row id)."""
        with closing(sqlite3.connect(self.path)) as db, db:
            cur = db.execute(sql, args)
            return cur.fetchall(), cur.lastrowid

    def add(self, mode, name, score):
        return self._run("INSERT INTO scores (mode, name, score) VALUES (?, ?, ?)",
                         (mode, name[:3].upper(), int(score)))[1]

    def top(self, mode, limit=10):
        """Best first; ties go to whoever got there first."""
        return self._run("SELECT id, name, score, date FROM scores WHERE mode = ? "
                         "ORDER BY score DESC, id LIMIT ?", (mode, limit))[0]

    def best(self, mode):
        rows = self.top(mode, 1)
        return rows[0][2] if rows else 0
