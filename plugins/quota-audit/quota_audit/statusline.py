"""Put the recorder in front of the user's Claude Code status line, and take it out again.

The new command carries the user's own command as its last argument, so each settings file keeps its own. It runs
that command itself when the recorder or Python is gone, for example after the data folder was deleted.
"""

import json
import os
import shlex
import shutil
import sys
import time
from pathlib import Path

from .claude import config_dir
from .ledger import home

SOURCE = Path(__file__).with_name("recorder.py")
COPY = "statusline-recorder.py"
OLD_COPY = "recorder.py"  # of 0.1.0, which the plugin of the other tool may still be and then puts back
NAME = "quota-audit"
SESSION_DAYS = 30
# $1 is the Python that ran the setup, $2 the recorder, $3 the user's own command.
SCRIPT = (
    'p=$1; [ -x "$p" ] || p=$(command -v python3); [ -n "$p" ] && [ -f "$2" ] && exec "$p" "$2" "$3"; exec sh -c "$3"'
)


class CannotChange(Exception):
    """The settings file is not one that we can safely rewrite."""


def install() -> bool:
    """Returns False when the recorder was already in place and works."""
    folder = home()
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(SOURCE, folder / COPY)
    settings = read_settings()
    line = settings.get("statusLine") or {}
    own = own_command(line)
    if own is None:
        own = line.get("command") or ""
    command = shlex.join(["sh", "-c", SCRIPT, NAME, python(), str(folder / COPY), own])
    if line.get("command") == command:
        return False
    settings["statusLine"] = {"type": "command", **line, "command": command}
    write_settings(settings)
    if backup_path().exists():
        backup_path().chmod(0o600)  # 0.1.0 let everyone read it
    return True


def uninstall() -> bool:
    settings = read_settings()
    line = settings.get("statusLine") or {}
    own = own_command(line)
    if own is None:
        return False
    if own:
        line["command"] = own
    else:
        del settings["statusLine"]
    write_settings(settings)
    return True


def advice():
    """The message for a user whose status line is not as it should be, or None."""
    try:
        line = read_settings().get("statusLine") or {}
    except CannotChange:
        return "setup"
    if set_up_by_0_1_0(line):
        return "setup_again"
    return None if own_command(line) is not None and (home() / COPY).exists() else "setup"


def own_command(line: dict):
    """The user's own command inside ours ("" when they had none), or None when this is not our line."""
    words = split(line)
    if len(words) == 7 and words[:2] == ["sh", "-c"] and words[3] == NAME:
        return words[6]
    if not set_up_by_0_1_0(line):
        return None
    for path, key in ((home() / "statusline.json", "original"), (backup_path(), "statusLine")):
        try:
            return (json.loads(path.read_text(encoding="utf-8"))[key] or {}).get("command") or ""
        except (OSError, ValueError, KeyError):
            continue
    return ""


def set_up_by_0_1_0(line: dict) -> bool:
    words = split(line)
    return len(words) == 2 and Path(words[1]) == home() / OLD_COPY


def split(line: dict) -> list:
    try:
        return shlex.split(line.get("command") or "")
    except ValueError:
        return []


def python() -> str:
    """The Python behind a virtual environment, which may be deleted any day."""
    return getattr(sys, "_base_executable", None) or sys.executable


def refresh() -> None:
    """After a plugin update, bring the copied recorder up to date. Forget sessions that ended long ago."""
    copy = home() / COPY
    if copy.exists() and copy.read_bytes() != SOURCE.read_bytes():
        shutil.copyfile(SOURCE, copy)
    for session in (home() / "sessions").glob("*"):
        if time.time() - session.stat().st_mtime > SESSION_DAYS * 86400:
            session.unlink(missing_ok=True)


def settings_path() -> Path:
    return config_dir() / "settings.json"


def backup_path() -> Path:
    """What 0.1.0 left behind."""
    return config_dir() / "settings.json.before-quota-audit"


def read_settings() -> dict:
    path = settings_path()
    try:
        text = path.read_text(encoding="utf-8-sig").strip()
        settings = json.loads(text) if text else {}
    except FileNotFoundError:
        return {}
    except ValueError as problem:
        raise CannotChange(f"{path} is not valid JSON: {problem}") from None
    if not isinstance(settings, dict):
        raise CannotChange(f"{path} does not hold a JSON object")
    return settings


def write_settings(settings: dict) -> None:
    """Replace the file in one step. It may hold keys, so nobody gets to read it who could not before."""
    path = settings_path().resolve()  # dotfiles are often symlinks
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = path.with_name("settings.json.quota-audit-new")
    fresh.unlink(missing_ok=True)
    mode = path.stat().st_mode & 0o777 if path.exists() else 0o600
    with open(os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as out:
        out.write(json.dumps(settings, indent=2, ensure_ascii=False) + "\n")
    fresh.chmod(mode)
    fresh.replace(path)
