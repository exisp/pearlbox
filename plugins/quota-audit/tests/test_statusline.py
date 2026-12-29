import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PROGRAM = Path(__file__).resolve().parent.parent / "scripts" / "quota-audit"
STATUS = {
    "session_id": "s1",
    "rate_limits": {
        "five_hour": {"used_percentage": 23.5, "resets_at": 1738425600},
        "seven_day": {"used_percentage": 41.2, "resets_at": 1738857600},
    },
}


class StatusLine(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.settings = self.root / "claude" / "settings.json"
        self.settings.parent.mkdir()
        self.env = {
            **os.environ,
            "QUOTA_AUDIT_HOME": str(self.root / "my data"),
            "CLAUDE_CONFIG_DIR": str(self.settings.parent),
            "CODEX_HOME": str(self.root / "codex"),
            "QUOTA_AUDIT_LANG": "en",
        }

    def program(self, *arguments):
        done = subprocess.run(
            [sys.executable, str(PROGRAM), *arguments], env=self.env, stdout=subprocess.PIPE, check=True
        )
        return done.stdout.decode("utf-8")

    def draw(self, text):
        command = json.loads(self.settings.read_text())["statusLine"]["command"]
        done = subprocess.run(
            command, shell=True, env=self.env, input=text.encode(), stdout=subprocess.PIPE, check=True
        )
        return done.stdout.decode("utf-8").strip()

    def recorded(self):
        path = self.root / "my data" / "claude-samples.jsonl"
        return path.read_text().splitlines() if path.exists() else []

    def test_the_users_own_line_keeps_showing_and_comes_back_on_undo(self):
        before = {"model": "opus", "statusLine": {"type": "command", "command": "tr a-z A-Z | cut -c3-9", "padding": 2}}
        self.settings.write_text(json.dumps(before))
        self.program("setup")
        self.assertIn("Already", self.program("setup"))
        self.assertEqual(self.draw(json.dumps(STATUS)), "SESSION")
        self.assertEqual(self.draw("not json"), "T JSON")
        self.assertEqual(len(self.recorded()), 1)
        self.program("setup", "--undo")
        self.assertEqual(json.loads(self.settings.read_text()), before)

    def test_without_a_line_of_their_own_the_user_sees_the_percentages(self):
        self.program("setup")
        self.assertEqual(self.draw(json.dumps(STATUS)), "5h 24% · 7d 41%")
        self.draw(json.dumps(STATUS))
        self.assertEqual(len(self.recorded()), 1, "unchanged numbers are written once")
        STATUS["rate_limits"]["five_hour"]["used_percentage"] = 25
        self.draw(json.dumps(STATUS))
        self.assertEqual(len(self.recorded()), 2)
        self.program("setup", "--undo")
        self.assertEqual(json.loads(self.settings.read_text()), {})

    def test_check_works_on_an_empty_machine(self):
        self.assertIn("/quota-audit:setup", self.program("check"))

    def test_a_waiting_alert_is_shown_once(self):
        folder = self.root / "my data"
        folder.mkdir()
        (folder / "refreshed").touch()
        (folder / "alert.json").write_text(json.dumps({"text": "less"}))
        self.assertEqual(json.loads(self.program("hook")), {"systemMessage": "less"})
        self.assertEqual(self.program("hook"), "")


if __name__ == "__main__":
    unittest.main()
