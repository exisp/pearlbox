import os
import unittest
from unittest import mock

from upgrade_check import claude, codex, render
from upgrade_check.compare import compare
from upgrade_check.probe import LINES, Facts


def facts(start=1000, tools=("Read",), model="m", shell=5000, **arrived):
    return Facts(model, start, set(tools), {"skill": True, "cache": True, **arrived}, {"shell-24K": shell})


def words(old, new, lang="en"):
    with mock.patch.dict(os.environ, {"UPGRADE_CHECK_LANG": lang}):
        return render.result("Claude Code", ("1", "2"), old, new, compare(old, new))


class Compare(unittest.TestCase):
    def test_no_difference_is_no_warning(self):
        found = compare(facts(), facts())
        self.assertFalse(found.warning)
        self.assertEqual(found.same, 4)

    def test_lost_instructions_warn_and_found_ones_do_not(self):
        self.assertTrue(compare(facts(), facts(skill=False)).warning)
        self.assertFalse(compare(facts(skill=False), facts()).warning)
        self.assertIn("LOST: the description of a project skill", words(facts(), facts(skill=False)))
        self.assertIn("CACHE", words(facts(), facts(cache=False)))

    def test_what_neither_version_sends_is_named_and_not_called_the_same(self):
        old, new = facts(skill=False, cache=False), facts(skill=False, cache=False)
        self.assertEqual(compare(old, new).same, 2)
        self.assertFalse(compare(old, new).warning)
        self.assertIn("neither version sends the description of a project skill", words(old, new))
        self.assertIn("the prompt cache applies in neither version", words(old, new))

    def test_only_growth_of_a_quarter_warns(self):
        self.assertFalse(compare(facts(), facts(shell=6000)).warning)
        self.assertFalse(compare(facts(), facts(shell=1000)).warning)
        self.assertTrue(compare(facts(), facts(shell=6500)).warning)
        self.assertIn("prints 24K, 5.0K → 20.0K characters (+300%)", words(facts(), facts(shell=20000)))

    def test_tools_and_model_are_mentioned(self):
        text = words(facts(tools=("Read", "Task")), facts(tools=("Read", "Agent"), model="n"))
        for part in ("Task", "Agent", "m → n"):
            self.assertIn(part, text)

    def test_our_own_tool_is_not_news_when_its_name_changes(self):
        names = ("mcp__probe__print_lines", "mcp__probe__.print_lines", "mcp__probe.print_lines")
        for old, new in zip(names, names[1:]):
            found = compare(facts(tools=[old]), facts(tools=[new]))
            self.assertEqual(found.tools_gone + found.tools_new, [])

    def test_everything_checked_has_a_name_in_both_languages(self):
        self.assertEqual(render.TEXT["en"].keys(), render.TEXT["zh"].keys())
        for lang in render.TEXT:
            with mock.patch.dict(os.environ, {"UPGRADE_CHECK_LANG": lang}):
                for tool, agent in (("Claude Code", claude), ("Codex", codex)):
                    for what in (*agent.MARKERS, "shell", "mcp", "start", *(f"shell-{size}" for size in LINES)):
                        self.assertNotIn("{", render.name(what, tool))
