"""The local ledger: every quota reading and every model response, kept in one SQLite file.

Claude Code deletes transcripts after a while, so readings and usage are copied here first.
Only numbers and labels are stored. Prompts, file paths and account names never are.
"""

import os
import sqlite3
from pathlib import Path
from typing import NamedTuple, Optional


class Sample(NamedTuple):
    """A quota percentage the vendor reported at one moment."""

    tool: str
    limit: str
    minutes: int
    plan: str
    account: str
    t: float
    pct: float
    resets_at: float


class Usage(NamedTuple):
    """Tokens of one model response. `input` excludes everything read from or written to cache."""

    tool: str
    id: str
    t: float
    model: str
    client: str
    speed: str
    input: int
    write_5m: int
    write_1h: int
    cache_read: int
    output: int


SCHEMA = """
CREATE TABLE IF NOT EXISTS samples (
  tool TEXT, "limit" TEXT, minutes INTEGER, plan TEXT, account TEXT,
  t REAL, pct REAL, resets_at REAL,
  PRIMARY KEY (tool, "limit", minutes, account, t, pct, resets_at)
);
CREATE TABLE IF NOT EXISTS usage (
  tool TEXT, id TEXT, t REAL, model TEXT, client TEXT, speed TEXT,
  input INTEGER, write_5m INTEGER, write_1h INTEGER, cache_read INTEGER, output INTEGER,
  PRIMARY KEY (tool, id)
);
CREATE INDEX IF NOT EXISTS usage_by_time ON usage (tool, t);
CREATE TABLE IF NOT EXISTS files (path TEXT PRIMARY KEY, size INTEGER, mtime REAL);
"""


def home() -> Path:
    return Path(os.environ.get("QUOTA_AUDIT_HOME") or Path.home() / ".quota-audit")


class Ledger:
    def __init__(self, path: Optional[Path] = None):
        path = path or home() / "ledger.db"
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), timeout=10)
        self.db.executescript(SCHEMA)

    def changed(self, path: Path) -> bool:
        stat = path.stat()
        row = self.db.execute("SELECT size, mtime FROM files WHERE path = ?", (str(path),)).fetchone()
        return row != (stat.st_size, stat.st_mtime)

    def add(self, path: Path, samples, usages) -> None:
        """Store what one log file holds. Reading the same file twice changes nothing."""
        stat = path.stat()
        with self.db:
            self.db.executemany("INSERT OR IGNORE INTO samples VALUES (?,?,?,?,?,?,?,?)", samples)
            # A streamed response is logged several times; the last line has the final output count.
            self.db.executemany(
                "INSERT INTO usage VALUES (?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT (tool, id) DO UPDATE SET output = max(output, excluded.output)",
                usages,
            )
            self.db.execute("INSERT OR REPLACE INTO files VALUES (?,?,?)", (str(path), stat.st_size, stat.st_mtime))

    def samples(self, since: float):
        rows = self.db.execute("SELECT * FROM samples WHERE t >= ? ORDER BY t", (since,))
        return [Sample(*row) for row in rows]

    def usage(self, tool: str, since: float):
        rows = self.db.execute("SELECT * FROM usage WHERE tool = ? AND t >= ? ORDER BY t", (tool, since))
        return [Usage(*row) for row in rows]
