import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from upgrade_check import probe, process
from upgrade_check.server import stand_in


class Launch(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def run_python(self, code, **extra):
        probe.launch([sys.executable, "-c", code], self.root, self.root, "http://127.0.0.1:9", **extra)

    def test_keys_and_settings_of_the_user_stay_out(self):
        code = "import os, json; json.dump(dict(os.environ), open('env.json', 'w'))"
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "secret", "CODEX_HOME": "/real"}):
            self.run_python(code, PROBE_KEY="none")
        env = (self.root / "env.json").read_text()
        self.assertNotIn("secret", env)
        self.assertNotIn("/real", env)
        self.assertIn(f'"HOME": "{self.root}"', env)

    def test_a_crash_is_reported_with_its_last_words(self):
        with self.assertRaisesRegex(probe.ProbeFailed, "broken build"):
            self.run_python("raise SystemExit('broken build')")

    def test_a_hang_ends_with_its_children(self):
        child = "import time; time.sleep(2); open('alive', 'w')"
        code = f"import subprocess, sys; subprocess.run([sys.executable, '-c', {child!r}])"
        with mock.patch.object(probe, "TIMEOUT", 1), self.assertRaisesRegex(probe.ProbeFailed, "no answer"):
            self.run_python(code)
        time.sleep(2)
        self.assertFalse((self.root / "alive").exists())

    def test_nothing_starts_after_the_check_was_stopped(self):
        with mock.patch.object(process, "closed", False):
            process.stop_all()
            with self.assertRaises(RuntimeError):
                self.run_python("open('alive', 'w')")
        self.assertFalse((self.root / "alive").exists())
        self.run_python("open('alive', 'w')")


class StandIn(unittest.TestCase):
    def test_it_does_not_look_up_names(self):
        with mock.patch("socket.getfqdn", side_effect=AssertionError("slow on some Macs")):
            with stand_in(lambda body: None) as (url, _):
                self.assertRegex(url, r"^http://127\.0\.0\.1:\d+$")

    def test_it_records_what_it_answers_and_refuses_the_rest(self):
        with stand_in(lambda body: [{"type": "done"}] if "messages" in body else None) as (url, bodies):
            with urlopen(Request(url, b'{"stream": true, "messages": []}')) as reply:
                self.assertIn(b'data: {"type": "done"}', reply.read())
            for request in (url, Request(url, b'{"stream": true}'), Request(url, b"[]"), Request(url, b"\x00")):
                with self.assertRaises(HTTPError) as refused:
                    urlopen(request)
                refused.exception.close()
        self.assertEqual(bodies, [{"stream": True, "messages": []}])
