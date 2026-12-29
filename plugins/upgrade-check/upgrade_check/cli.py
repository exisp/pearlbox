"""Command line: install two versions, run both against the stand-in, print what changed."""

import argparse
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import __version__, claude, codex, render
from .compare import compare
from .install import InstallFailed, install, installed, resolve
from .probe import ProbeFailed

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
    try:
        return run(options)
    except InstallFailed as problem:
        print(problem, file=sys.stderr)
        return 2


def run(options) -> int:
    name, agent = TOOLS[options.tool]
    old = options.old or installed(agent.COMMAND)
    if not old:
        print(render.say("missing", tool=name), file=sys.stderr)
        return 2
    versions = [resolve(agent.PACKAGE, version) for version in (old, options.new)]
    if versions[0] == versions[1]:
        print(render.say("newest", tool=name, version=versions[0]))
        return 0
    print(render.say("installing", tool=name, old=versions[0], new=versions[1]), file=sys.stderr)

    def check(version):
        folder = Path(top) / version
        program = install(agent.PACKAGE, version, agent.COMMAND, folder / "npm")
        try:
            return agent.probe(program, folder, options.model)
        except ProbeFailed as problem:
            return problem

    with tempfile.TemporaryDirectory(prefix="upgrade-check-") as top:
        with ThreadPoolExecutor() as pool:
            facts = list(pool.map(check, versions))
    failures = [(version, fact) for version, fact in zip(versions, facts) if isinstance(fact, ProbeFailed)]
    for version, problem in failures:
        print(render.say("failed", tool=name, version=version, reason=problem), file=sys.stderr)
    if failures:
        return 2
    found = compare(*facts)
    print(render.result(name, versions, *facts, found))
    return 1 if found.warning else 0
