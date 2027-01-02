import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from quota_audit.statusline import python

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

    def run_program(self, *arguments, input_="", **env):
        return subprocess.run(
            [sys.executable, str(PROGRAM), *arguments],
            env={**self.env, **env},
            input=input_.encode(),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=60,
        )

    def program(self, *arguments, **options):
        done = self.run_program(*arguments, **options)
        self.assertEqual((done.returncode, done.stderr), (0, b""))
        return done.stdout.decode("utf-8")

    def line(self):
        return json.loads(self.settings.read_text())["statusLine"]

    def draw(self, text, **env):
        done = subprocess.run(
            self.line()["command"],
            shell=True,
            env={**self.env, **env},
            input=text.encode(),
            stdout=subprocess.PIPE,
            check=True,
            timeout=60,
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
        moved = json.loads(json.dumps(STATUS))
        moved["rate_limits"]["five_hour"]["used_percentage"] = 25
        self.draw(json.dumps(moved))
        self.assertEqual(len(self.recorded()), 2)
        self.program("setup", "--undo")
        self.assertEqual(json.loads(self.settings.read_text()), {})

    def test_an_idle_session_does_not_repeat_its_old_numbers(self):
        self.program("setup")
        self.draw(json.dumps(STATUS))
        (session,) = (self.root / "my data" / "sessions").iterdir()
        os.utime(session, (1, 1))
        self.draw(json.dumps(STATUS))
        self.assertEqual(len(self.recorded()), 1, "redrawn, but the model said nothing new")
        os.utime(session, (1, 1))
        self.draw(json.dumps({**STATUS, "cost": {"total_api_duration_ms": 2300}}))
        self.assertEqual(len(self.recorded()), 2, "the model answered and the numbers stayed")

    def test_the_users_own_line_survives_without_python_or_the_data_folder(self):
        own = """printf '%s' "it's \\$5" """
        self.settings.write_text(json.dumps({"statusLine": {"type": "command", "command": own}}))
        self.program("setup")
        command = self.line()["command"]
        self.assertEqual(self.draw("{}"), "it's $5")
        self.settings.write_text(
            json.dumps({"statusLine": {"command": command.replace(shlex.quote(python()), "/gone/python3")}})
        )
        self.assertIn("/gone/python3", self.line()["command"])
        self.draw(json.dumps(STATUS))
        self.assertEqual(len(self.recorded()), 1, "another python3 takes over")
        self.assertEqual(self.draw(json.dumps(STATUS), PATH=str(self.path_without_python())), "it's $5")
        shutil.rmtree(self.root / "my data")
        self.assertEqual(self.draw("{}"), "it's $5")
        self.assertIn("/quota-audit:setup", self.program("check"))
        self.program("setup", "--undo")
        self.assertEqual(self.line()["command"], own)

    def test_the_users_own_line_survives_a_python_that_does_not_work(self):
        self.settings.write_text(json.dumps({"statusLine": {"type": "command", "command": "echo mine"}}))
        self.program("setup")
        command = self.line()["command"].replace(shlex.quote(python()), "/gone/python3")
        self.settings.write_text(json.dumps({"statusLine": {"command": command}}))
        broken = self.path_without_python() / "python3"  # like the one of macOS without its developer tools
        broken.write_text("#!/bin/sh\necho xcode-select: error: invalid active developer path\nexit 1\n")
        broken.chmod(0o755)
        self.assertEqual(self.draw(json.dumps(STATUS), PATH=f"{broken.parent}:/usr/bin:/bin"), "mine")

    def test_check_notices_why_nothing_is_recorded(self):
        self.program("setup")
        self.assertNotIn("setup", self.program("check"))
        there = self.settings.read_text()
        self.settings.write_text(there.replace("my data", "data of another computer"))
        self.assertIn("/quota-audit:setup", self.program("check"))
        self.settings.write_text(json.dumps({**json.loads(there), "disableAllHooks": True}))
        for command in ("setup", "check"):
            self.assertIn("disableAllHooks", self.program(command))
            self.assertNotIn("Recording", self.program(command))

    def path_without_python(self):
        folder = self.root / "bin"
        folder.mkdir()
        (folder / "sh").symlink_to(shutil.which("sh"))
        return folder

    def test_two_configurations_keep_their_own_lines(self):
        other = self.root / "work"
        other.mkdir()
        for folder, text in ((self.settings.parent, "personal"), (other, "work")):
            line = {"statusLine": {"type": "command", "command": f"echo {text}"}}
            (folder / "settings.json").write_text(json.dumps(line))
            self.program("setup", CLAUDE_CONFIG_DIR=str(folder))
        self.assertEqual(self.draw("{}"), "personal")
        self.program("setup", "--undo")
        self.assertEqual(self.line()["command"], "echo personal")
        self.assertIn("recorder.py", (other / "settings.json").read_text())

    def test_two_configurations_set_up_by_0_1_0_get_their_own_lines_back(self):
        mine, work = ({"type": "command", "command": f"echo {text}"} for text in ("mine", "work"))
        for own, other in ((mine, work), (mine, None), (None, work)):
            for steps in ((["--undo"],), ([], ["--undo"])):
                folder, backup = self.set_up_by_0_1_0(own)
                (folder / "statusline.json").write_text(json.dumps({"original": other}))  # the second setup
                for step in steps:
                    self.program("setup", *step)
                self.assertEqual(json.loads(self.settings.read_text()), {"statusLine": own} if own else {})
                backup.unlink()

    def test_settings_stay_as_private_as_they_were(self):
        for mode in (0o600, 0o640):
            self.settings.write_text(json.dumps({"env": {"TOKEN": "secret"}}))
            self.settings.chmod(mode)
            self.program("setup")
            self.assertEqual(self.settings.stat().st_mode & 0o777, mode)
            self.assertEqual([path.name for path in self.settings.parent.iterdir()], ["settings.json"])

    def test_linked_empty_and_marked_settings_files_work(self):
        real = self.root / "dotfiles.json"
        self.settings.symlink_to(real)
        for content in (b"", b'\xef\xbb\xbf{"model": "opus"}'):
            real.write_bytes(content)
            self.program("setup")
            self.assertIn("statusLine", json.loads(real.read_text()))
        self.assertTrue(self.settings.is_symlink())

    def test_settings_that_cannot_be_read_are_left_alone(self):
        self.settings.write_text("{ // mine\n}")
        done = self.run_program("setup")
        self.assertEqual(done.returncode, 2)
        self.assertIn(b"not valid JSON", done.stderr)
        self.assertEqual(self.settings.read_text(), "{ // mine\n}")
        self.program("check")

    def set_up_by_0_1_0(self, own):
        """What the setup of 0.1.0 leaves, for a user with this status line or none."""
        folder = self.root / "my data"
        folder.mkdir(exist_ok=True)
        (folder / "statusline.json").write_text(json.dumps({"original": own}))
        (folder / "recorder.py").write_text("print('old')")
        backup = self.settings.with_name("settings.json.before-quota-audit")
        backup.write_text(json.dumps({"statusLine": own} if own else {}))
        backup.chmod(0o644)
        line = {**(own or {"type": "command"}), "command": shlex.join([sys.executable, str(folder / "recorder.py")])}
        self.settings.write_text(json.dumps({"statusLine": line}))
        return folder, backup

    def test_a_setup_made_by_0_1_0_is_taken_over(self):
        for own in ({"type": "command", "command": "echo mine", "padding": 1}, None):
            back = {"statusLine": own} if own else {}
            for steps in ((["--undo"],), ([], ["--undo"])):
                _, backup = self.set_up_by_0_1_0(own)
                self.assertIn("/quota-audit:setup once more", self.program("check"))
                for step in steps:
                    self.program("setup", *step)
                self.assertEqual(json.loads(self.settings.read_text()), back)
                self.assertEqual(backup.stat().st_mode & 0o777, 0o600)

            folder, _ = self.set_up_by_0_1_0(own)
            shutil.rmtree(folder)
            self.program("setup", "--undo")
            self.assertEqual(json.loads(self.settings.read_text()), back, "also when the data folder was deleted first")

    def test_0_1_0_in_the_other_tool_does_no_harm_after_the_setup(self):
        folder, backup = self.set_up_by_0_1_0({"type": "command", "command": "echo mine"})
        self.program("refresh")
        self.assertEqual(backup.stat().st_mode & 0o777, 0o600)
        self.program("setup")
        (folder / "recorder.py").write_text("print('put back by the other plugin')")
        self.assertEqual(self.draw(json.dumps(STATUS)), "mine")
        self.assertEqual(len(self.recorded()), 1)
        self.assertNotIn("/quota-audit:setup", self.program("check"))

    def test_0_1_0_in_the_other_tool_can_undo_the_setup(self):
        for own in ({"type": "command", "command": "echo mine", "padding": 1}, None):
            self.settings.write_text(json.dumps({"statusLine": own} if own else {}))
            self.program("setup")
            saved = self.root / "my data" / "statusline.json"  # which 0.1.0 puts back
            self.assertEqual(json.loads(saved.read_text()), {"original": own})
            saved.unlink()

    def test_check_works_on_an_empty_machine(self):
        self.assertIn("/quota-audit:setup", self.program("check"))

    def test_a_waiting_alert_is_shown_once(self):
        folder = self.root / "my data"
        folder.mkdir()
        (folder / "refreshed").touch()
        (folder / "alert.json").write_text(json.dumps({"text": "less"}))
        log = self.root / "rollout.jsonl"
        log.write_text(json.dumps({"payload": {"source": "exec"}}) + "\n")
        start = json.dumps({"transcript_path": str(log)})
        self.assertEqual(self.program("hook", input_=start), "", "nobody reads the screen of codex exec")
        self.assertEqual(self.program("hook", CLAUDE_CODE_SESSION_ATTENDED="0"), "", "or of claude -p")
        log.write_text(json.dumps({"payload": {"source": "cli"}}) + "\n")
        self.assertEqual(json.loads(self.program("hook", input_=start)), {"systemMessage": "less"})
        self.assertEqual(self.program("hook"), "")
        (folder / "alert.json").write_text("{cut")
        self.assertEqual(self.program("hook"), "")

    def test_a_folder_that_cannot_be_written_is_explained(self):
        (self.root / "my data").write_text("in the way")
        done = self.run_program("check")
        self.assertEqual(done.returncode, 2)
        self.assertIn(b"sandbox", done.stderr)
        self.assertNotIn(b"Traceback", done.stderr)
        self.assertEqual(self.program("hook"), "")


if __name__ == "__main__":
    unittest.main()
