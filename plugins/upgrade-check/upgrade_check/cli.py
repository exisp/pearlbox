"""Command line: install two versions, run both against the stand-in, print what changed."""

import argparse
import os
import signal
import sys
import tempfile
import traceback
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path

from . import __version__, claude, codex, render
from .compare import compare
from .install import InstallFailed, Npm, installed
from .probe import ProbeFailed
from .process import stop_all

TOOLS = {"claude": ("Claude Code", claude), "codex": ("Codex", codex)}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="upgrade-check",
        description="Compare what two versions of a coding agent send to the model. "
        "Exit code: 0 fine, 1 something was lost or grew by 25%% or more, 2 the check did not run.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("tool", choices=TOOLS)
    parser.add_argument("--from", dest="old", metavar="VERSION", help="default: the version you have installed")
    parser.add_argument("--to", dest="new", metavar="VERSION", default="latest", help="default: the newest version")
    parser.add_argument("--model", help="run both versions with this model instead of their defaults")
    options = parser.parse_args(argv)
    for number in (signal.SIGTERM, signal.SIGHUP):  # clean up, as after Ctrl-C
        if signal.getsignal(number) == signal.SIG_DFL:
            signal.signal(number, lambda number, _: sys.exit(128 + number))
    try:
        return run(options)
    except (InstallFailed, OSError) as problem:
        print(problem, file=sys.stderr)
    except Exception:  # Python would exit with 1, which has a meaning here
        traceback.print_exc()
    return 2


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
        for folder in agent.MANAGED:
            if os.path.isdir(folder) and os.listdir(folder):
                print(render.say("managed", folder=folder), file=sys.stderr)
        print(render.say("installing", tool=name, old=versions[0], new=versions[1]), file=sys.stderr)

        def check(version):
            folder = Path(top) / version
            program = npm.install(agent.PACKAGE, version, agent.COMMAND, folder / "npm")
            try:
                return agent.probe(program, folder, options.model)
            except ProbeFailed as problem:
                return problem

        with ThreadPoolExecutor() as pool:
            try:
                jobs = [pool.submit(check, version) for version in versions]
                while wait(jobs, timeout=0.5).not_done:  # in steps, because Python misses signals in one long wait
                    pass
                facts = [job.result() for job in jobs]
            except BaseException:  # also Ctrl-C: do not wait for the other version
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


def work_folder() -> Path:
    """The folder for temporary files. An agent may have pointed it into the scratch folder of its session, and
    Claude Code sends no CLAUDE.md from there."""
    folder = Path(tempfile.gettempdir())
    if "scratchpad" in folder.parts:
        for parent in folder.parents:
            if parent.name.startswith("claude-"):
                return parent
    return folder
