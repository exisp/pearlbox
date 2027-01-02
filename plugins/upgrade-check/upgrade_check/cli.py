"""Command line: install two versions, run both against the stand-in, print what changed."""

import argparse
import os
import signal
import sys
import tempfile
import traceback
from concurrent.futures import ThreadPoolExecutor, wait
from glob import iglob
from itertools import chain
from pathlib import Path

from . import __version__, claude, codex, render
from .compare import compare
from .install import InstallFailed, Npm, installed
from .probe import ProbeFailed, TimedOut
from .process import stop_all

SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
TOOLS = {"claude": ("Claude Code", claude), "codex": ("Codex", codex)}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="upgrade-check",
        description="Compare what two versions of a coding agent send to the model. "
        "Exit code: 0 fine, 1 something was lost or grew by 25% or more, 2 the check did not run.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("tool", choices=TOOLS)
    parser.add_argument("--from", dest="old", metavar="VERSION", help="default: the version you have installed")
    parser.add_argument("--to", dest="new", metavar="VERSION", default="latest", help="default: the newest version")
    parser.add_argument("--model", help="run both versions with this model instead of their defaults")
    options = parser.parse_args(argv)
    for number in SIGNALS:
        if signal.getsignal(number) != signal.SIG_IGN:
            signal.signal(number, leave)
    try:
        return run(options)
    except (InstallFailed, OSError) as problem:
        print(problem, file=sys.stderr)
    except Exception:  # Python would exit with 1, which has a meaning here
        traceback.print_exc()
    return 2


def leave(number, _) -> None:
    """Clean up and end. A second Ctrl-C must not cut the clean-up short."""
    for each in SIGNALS:
        signal.signal(each, signal.SIG_IGN)
    sys.exit(128 + number)


def run(options) -> int:
    name, agent = TOOLS[options.tool]
    old = options.old or installed(agent.COMMAND)
    if not old:
        print(render.say("missing", tool=name), file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix="upgrade-check-", dir=work_folder()) as top:
        npm = Npm(Path(top) / "npm-cache")
        versions = [npm.resolve(agent.PACKAGE, version) for version in (old, options.new)]
        if versions[0] == versions[1]:
            print(render.say("newest", tool=name, version=versions[0]))
            return 0
        for place in filter(in_use, chain(*map(iglob, agent.MANAGED))):
            print(render.say("managed", place=place), file=sys.stderr)
        print(render.say("installing", tool=name, old=versions[0], new=versions[1]), file=sys.stderr)

        def check(version):
            folder = Path(top) / version
            program = npm.install(agent.PACKAGE, version, agent.COMMAND, folder / "npm")
            try:
                try:
                    return agent.probe(program, folder / "1", options.model)
                except TimedOut:  # Codex 0.136.0 waits forever in about 1 of 16 runs, after an answer of the MCP server
                    return agent.probe(program, folder / "2", options.model)
            except ProbeFailed as problem:
                return problem

        with ThreadPoolExecutor() as pool:
            try:
                jobs = [pool.submit(check, version) for version in versions]
                while (state := wait(jobs, timeout=0.5)).not_done:  # Python misses signals in one long wait
                    for job in state.done:
                        job.result()  # raises if the download failed
                facts = [job.result() for job in jobs]
            except BaseException:  # also a signal: do not wait for the other version
                stop_all()
                raise
    failures = [(version, fact) for version, fact in zip(versions, facts) if isinstance(fact, ProbeFailed)]
    for version, problem in failures:
        print(render.say("failed", tool=name, version=version, reason=problem), file=sys.stderr)
    if failures:
        return 2
    found = compare(*facts)
    print(render.result(name, versions, *facts, found))
    return 1 if found.warning else 0


def in_use(place: str) -> bool:
    """False for an empty folder."""
    try:
        return bool(os.listdir(place))
    except OSError:  # a file, or a folder whose files may still be readable for someone who knows their names
        return True


def work_folder() -> Path:
    """The folder for temporary files. An agent may have pointed it into the scratch folder of its session, and
    Claude Code sends no CLAUDE.md from there."""
    folder = Path(tempfile.gettempdir())
    if "scratchpad" in folder.parts:
        for parent in folder.parents:
            if parent.name.startswith("claude-"):
                return parent
    return folder
