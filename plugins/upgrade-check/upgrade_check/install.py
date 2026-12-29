"""Find the installed version, and put any version from npm into a throwaway folder."""

import json
import re
import shutil
import subprocess
from pathlib import Path


class InstallFailed(Exception):
    pass


def installed(command: str):
    """The version on the user's PATH, or None."""
    if not shutil.which(command):
        return None
    done = subprocess.run([command, "--version"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=False)
    found = re.search(r"\d+\.\d+\.\d+\S*", done.stdout.decode("utf-8", "replace"))
    return found and found.group()


def npm(*arguments) -> str:
    if not shutil.which("npm"):
        raise InstallFailed("npm was not found; it is needed to download the versions")
    done = subprocess.run(["npm", *arguments], stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    if done.returncode:
        raise InstallFailed(done.stderr.decode("utf-8", "replace").strip()[-1000:])
    return done.stdout.decode("utf-8")


def resolve(package: str, version: str) -> str:
    """Turn a tag such as `latest` into a version number, and make sure the version exists."""
    found = npm("view", f"{package}@{version}", "version", "--json").strip()
    if not found or not isinstance(json.loads(found), str):
        raise InstallFailed(f"{package} has no single version {version}")
    return json.loads(found)


def install(package: str, version: str, command: str, folder: Path) -> Path:
    npm("install", "--prefix", str(folder), "--no-audit", "--no-fund", f"{package}@{version}")
    return folder / "node_modules" / ".bin" / command
