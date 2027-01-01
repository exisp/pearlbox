"""The whole command, with a stand-in for npm that installs a stand-in for Codex."""

import argparse
import io
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from upgrade_check import cli, codex
from upgrade_check.install import InstallFailed, Npm
from upgrade_check.probe import Facts, TimedOut

PROGRAM = Path(__file__).parent.parent / "scripts" / "upgrade-check"
# Like npm 12: answers with a list and does not run the package's own script, which puts the program in its place.
NPM = """#!{python}
import json, os, sys, time
from pathlib import Path
version = next(word for word in sys.argv if "codex@" in word).rpartition("@")[2]
Path(os.environ.get("NODE_COMPILE_CACHE") or os.environ["TMPDIR"], "compiled").mkdir(parents=True, exist_ok=True)
if sys.argv[1] == "view":
    print(json.dumps({{"many": ["1.0.0", "1.0.1"], "none": []}}.get(version, [version])))
elif version == "0.0.3":
    sys.exit("no such platform")
elif version == "0.0.4":
    time.sleep(30)
else:
    modules = Path(sys.argv[sys.argv.index("--prefix") + 1]) / "node_modules"
    package = modules / "@openai" / "codex"
    package.mkdir(parents=True)
    (modules / ".bin").mkdir()
    (package / "stub").write_text("not a program")
    (package / "stub").chmod(0o755)
    (package / "real").write_text("#!/bin/sh\\necho $$ > {root}/started; sleep 60")
    (package / "real").chmod(0o755)
    (modules / ".bin" / "codex").symlink_to(package / "stub")
    script = {{}} if version.startswith("0.0.") else {{"scripts": {{"postinstall": "mv real stub"}}}}
    (package / "package.json").write_text(json.dumps(script))
"""


class Command(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.work = self.root / "work"
        for name in ("bin", "work"):
            (self.root / name).mkdir()
        npm = self.root / "bin" / "npm"
        npm.write_text(NPM.format(python=sys.executable, root=self.root))
        npm.chmod(0o755)
        self.env = {"PATH": f"{self.root / 'bin'}:/usr/bin:/bin", "TMPDIR": str(self.work), "HOME": str(self.root)}
        self.env["UPGRADE_CHECK_LANG"] = "en"

    def start(self, old, new):
        command = [sys.executable, str(PROGRAM), "codex", "--from", old, "--to", new]
        return subprocess.Popen(command, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def end_of(self, check, seconds):
        try:
            return check.communicate(timeout=seconds)
        finally:
            check.kill()

    def test_a_program_that_cannot_start_is_not_taken_for_a_loss(self):
        with self.start("0.0.1", "0.0.2") as check:
            _, errors = self.end_of(check, 30)
        self.assertEqual(check.returncode, 2, errors)
        self.assertIn(b"Codex 0.0.1 did not run", errors)
        self.assertEqual(list(self.work.iterdir()), [])

    def test_a_failed_download_ends_the_check_at_once(self):
        for versions in (("0.0.3", "0.0.4"), ("0.0.4", "0.0.3")):
            with self.start(*versions) as check:
                _, errors = self.end_of(check, 15)
            self.assertEqual(check.returncode, 2)
            self.assertIn(b"no such platform", errors)
            self.assertEqual(list(self.work.iterdir()), [])

    def test_a_version_that_hangs_gets_a_second_try(self):
        runs = []

        def probe(program, root, model):
            root.mkdir(parents=True)  # the second try must not find what the first one left
            runs.append(program)
            if runs.count(program) == 1 or "2.0.1" in str(program):
                raise TimedOut("no answer")
            return Facts(model="sol", start=1, tools=set())

        with mock.patch.dict(os.environ, self.env), mock.patch.object(codex, "probe", probe):
            for new, code in (("2.0.0", 0), ("2.0.1", 2)):
                runs.clear()
                options = argparse.Namespace(tool="codex", old="1.0.0", new=new, model=None)
                with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                    self.assertEqual(cli.run(options), code)
                self.assertEqual(len(runs), 4)

    def test_company_settings_are_noticed_even_if_they_cannot_be_listed(self):
        (self.root / "me").mkdir()
        (self.root / "me" / "codex.plist").touch()
        places = [str(self.root / name) for name in ("missing", "work", "bin", "*/codex.plist")]
        options = argparse.Namespace(tool="codex", old="1.0.0", new="2.0.0", model=None)
        facts = Facts(model="sol", start=1, tools=set())
        for listdir, expected in (
            (os.listdir, ["bin", "me/codex.plist"]),
            (self.refuse, ["work", "bin", "me/codex.plist"]),
        ):
            with mock.patch.dict(os.environ, self.env), mock.patch("os.listdir", listdir):
                with mock.patch.multiple(codex, MANAGED=places, probe=lambda *_: facts):
                    with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as errors:
                        cli.run(options)
            warned = [line.split(" holds")[0] for line in errors.getvalue().splitlines() if "holds settings" in line]
            self.assertEqual(warned, [str(self.root / name) for name in expected])

    def refuse(self, place):
        raise PermissionError(13, "Permission denied", place)

    def test_nothing_stays_behind_when_it_is_stopped(self):
        for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            started = self.root / "started"
            if started.exists():
                started.unlink()
            with self.subTest(number), self.start("1.0.0", "2.0.0") as check:
                deadline = time.time() + 30
                while not (started.exists() and started.read_text().strip()) and time.time() < deadline:
                    time.sleep(0.05)
                while check.poll() is None and time.time() < deadline:  # someone impatient presses Ctrl-C many times
                    check.send_signal(number)
                    time.sleep(0.002)
                self.end_of(check, 10)
                self.assertEqual(check.returncode, 128 + number)
                self.assertEqual(list(self.work.iterdir()), [])
                with self.assertRaises(ProcessLookupError):
                    os.kill(int(started.read_text()), 0)

    def test_versions_are_found_and_installed_with_any_npm(self):
        npm = Npm(self.root / "cache")
        with mock.patch.dict(os.environ, self.env):
            self.assertEqual(npm.resolve("@openai/codex", "1.0.0"), "1.0.0")
            for version in ("many", "none"):
                with self.assertRaises(InstallFailed):
                    npm.resolve("@openai/codex", version)
            program = npm.install("@openai/codex", "1.0.0", "codex", self.root / "app")
        self.assertIn("sleep", program.read_text())

    def test_the_help_has_no_stray_signs(self):
        with redirect_stdout(io.StringIO()) as help_, self.assertRaises(SystemExit):
            cli.main(["--help"])
        self.assertIn("25% or more", " ".join(help_.getvalue().split()))

    def test_it_works_outside_the_scratch_folder_of_an_agent(self):
        for folder, expected in (
            ("/tmp/claude-501/-home-me/0b8f/scratchpad/tmp", "/tmp/claude-501"),
            ("/tmp/claude-501", "/tmp/claude-501"),
            ("/home/me/scratchpad", "/home/me/scratchpad"),
        ):
            with mock.patch.object(tempfile, "gettempdir", lambda folder=folder: folder):
                self.assertEqual(cli.work_folder(), Path(expected))
