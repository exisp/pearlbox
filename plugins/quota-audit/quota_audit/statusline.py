"""Put the recorder in front of the user's Claude Code status line, and take it out again."""

import json
import shlex
import shutil
import sys
from pathlib import Path

from .claude import config_dir
from .ledger import home

SOURCE = Path(__file__).with_name("recorder.py")


def installed() -> bool:
    return "recorder.py" in ((read_settings().get("statusLine") or {}).get("command") or "")


def install() -> bool:
    """Returns False when the recorder was already in place."""
    folder = home()
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(SOURCE, folder / "recorder.py")
    if installed():
        return False
    settings = read_settings()
    original = settings.get("statusLine")
    (folder / "statusline.json").write_text(json.dumps({"original": original}, indent=2), encoding="utf-8")
    command = " ".join(shlex.quote(Path(part).as_posix()) for part in (sys.executable, folder / "recorder.py"))
    settings["statusLine"] = {**(original or {"type": "command"}), "command": command}
    write_settings(settings)
    return True


def uninstall() -> bool:
    if not installed():
        return False
    settings = read_settings()
    saved = home() / "statusline.json"
    original = json.loads(saved.read_text(encoding="utf-8"))["original"] if saved.exists() else None
    if original:
        settings["statusLine"] = original
    else:
        del settings["statusLine"]
    write_settings(settings)
    return True


def refresh() -> None:
    """After a plugin update, bring the copied recorder up to date."""
    copy = home() / "recorder.py"
    if copy.exists() and copy.read_bytes() != SOURCE.read_bytes():
        shutil.copyfile(SOURCE, copy)


def settings_path() -> Path:
    return config_dir() / "settings.json"


def read_settings() -> dict:
    path = settings_path()
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def write_settings(settings: dict) -> None:
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        shutil.copyfile(path, path.with_name("settings.json.before-quota-audit"))
    fresh = path.with_name("settings.json.quota-audit-new")
    fresh.write_text(json.dumps(settings, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    fresh.replace(path.resolve())
