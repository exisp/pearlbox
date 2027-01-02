"""Find the installed version, and put any version from npm into a throwaway folder."""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from .process import run


class InstallFailed(Exception):
    pass


def installed(command: str):
    """The version on the user's PATH, or None."""
    if not shutil.which(command):
        return None
    done = run([command, "--version"])
    found = re.search(r"\d+\.\d+\.\d+\S*", done.stdout.decode("utf-8", "replace"))
    return found and found.group()


def output(done: subprocess.CompletedProcess) -> str:
    if done.returncode:
        raise InstallFailed(done.stderr.decode("utf-8", "replace").strip()[-1000:] or f"exit code {done.returncode}")
    return done.stdout.decode("utf-8")


class Npm:
    """npm with a cache of its own, which goes away with the folder. Works whatever the user's settings say about
    scripts and optional packages."""

    def __init__(self, cache: Path):
        self.cache = cache

    def run(self, *arguments) -> str:
        if not shutil.which("npm"):
            raise InstallFailed("npm was not found; it is needed to download the versions")
        env = {**os.environ, "NODE_COMPILE_CACHE": str(self.cache)}  # npm would put this one into the temporary folder
        return output(run(["npm", *arguments, "--cache", str(self.cache)], env=env))

    def resolve(self, package: str, version: str) -> str:
        """Turn a tag such as `latest` into a version number, and make sure the version exists."""
        found = self.run("view", f"{package}@{version}", "version", "--json").strip()
        found = json.loads(found) if found else []
        versions = found if isinstance(found, list) else [found]  # npm 12 always answers with a list
        if len(versions) != 1:
            raise InstallFailed(f"{package} has no single version {version}")
        return versions[0]

    def install(self, package: str, version: str, command: str, folder: Path) -> Path:
        options = ["--no-audit", "--no-fund", "--ignore-scripts", "--include=optional"]
        self.run("install", "--prefix", str(folder), *options, f"{package}@{version}")
        # npm 12 no longer runs this script by itself. It puts the program for this system in its place.
        home = folder / "node_modules" / package
        about = json.loads((home / "package.json").read_text(encoding="utf-8"))
        script = about.get("scripts", {}).get("postinstall")
        if script:
            output(run(script, shell=True, cwd=home))
        return folder / "node_modules" / ".bin" / command
