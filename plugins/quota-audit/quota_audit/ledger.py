"""The local ledger: every quota reading and every model response, kept in one SQLite file.

Claude Code deletes transcripts after a while, so readings and usage are copied here first.
Only numbers and labels are stored. Prompts, file paths and account names never are: a log file that
was read is remembered by a hash of its path.
"""

import hashlib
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


UNKNOWN_SHAPE = (ValueError, KeyError, TypeError, AttributeError, OverflowError)  # what odd log lines raise


def checked(row):
    """The same row if each value fits its column. Raises one of UNKNOWN_SHAPE otherwise."""
    for value, kind in zip(row, type(row).__annotations__.values()):
        if kind is str:
            value.encode()
        elif not abs(value) < 2**63:
            raise ValueError(f"not a number that fits: {value}")
    return row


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
CREATE TABLE IF NOT EXISTS logs (name TEXT PRIMARY KEY, size INTEGER, mtime REAL);
"""
# 0.1.0 kept plain paths in a table of this name, and may still do so from the plugin of the other tool.
OLD_FILES = "SELECT 1 FROM sqlite_master WHERE name = 'files'"
UPGRADE = """
PRAGMA secure_delete = ON;
BEGIN IMMEDIATE;
DROP TABLE IF EXISTS files;
UPDATE usage SET speed = 'standard' WHERE speed = 'default';
COMMIT;
VACUUM;
"""
# A streamed response is logged several times, and the last line has the final output count. The log of a forked session
# repeats responses of its parent, sometimes with zeros and the wrong speed.
ADD_USAGE = """
INSERT INTO usage VALUES (?,?,?,?,?,?,?,?,?,?,?)
ON CONFLICT (tool, id) DO UPDATE SET
  input = max(input, excluded.input), write_5m = max(write_5m, excluded.write_5m),
  write_1h = max(write_1h, excluded.write_1h), cache_read = max(cache_read, excluded.cache_read),
  output = max(output, excluded.output), t = min(t, excluded.t),
  speed = CASE WHEN excluded.output >= output THEN excluded.speed ELSE speed END
"""
FREE = "free"  # the speed of work that costs no quota


def home() -> Path:
    return Path(os.environ.get("QUOTA_AUDIT_HOME") or Path.home() / ".quota-audit")


class Ledger:
    def __init__(self, path: Optional[Path] = None):
        path = path or home() / "ledger.db"
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), timeout=10)
        self.db.executescript(SCHEMA)
        if self.db.execute(OLD_FILES).fetchone():
            self.db.executescript(UPGRADE)

    def unread(self, path: Path, newer_than: float = 0):
        """What to hand to `add` after reading this file, or None when there is nothing new in it.

        Taken before the reading: a line that arrives meanwhile makes the file unread again."""
        try:
            stat = path.stat()
        except FileNotFoundError:  # cleaned up or compressed a moment ago
            return None
        name = hashlib.sha256(str(path).encode("utf-8", "surrogateescape")).hexdigest()[:32]
        row = self.db.execute("SELECT size, mtime FROM logs WHERE name = ?", (name,)).fetchone()
        if stat.st_mtime < newer_than or row == (stat.st_size, stat.st_mtime):
            return None
        return name, stat.st_size, stat.st_mtime

    def add(self, file, samples, usages) -> None:
        """Store what one log file holds. Reading the same file twice changes nothing."""
        with self.db:
            self.db.executemany("INSERT OR IGNORE INTO samples VALUES (?,?,?,?,?,?,?,?)", samples)
            self.db.executemany(ADD_USAGE, usages)
            self.db.execute("INSERT OR REPLACE INTO logs VALUES (?,?,?)", file)

    def samples(self, since: float):
        rows = self.db.execute("SELECT * FROM samples WHERE t >= ? ORDER BY t", (since,))
        return [Sample(*row) for row in rows]

    def usage(self, tool: str, since: float):
        query = "SELECT * FROM usage WHERE tool = ? AND t >= ? AND speed != ? ORDER BY t"
        rows = self.db.execute(query, (tool, since, FREE))
        return [Usage(*row) for row in rows]
