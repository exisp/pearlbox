"""Requests here copy the shape of real ones from Claude Code 2.1.358 and Codex 0.117.0 and 0.180.0."""

import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from upgrade_check import claude, codex
from upgrade_check.probe import ProbeFailed, mark

LINES = "\n".join(map(str, range(1, 1501)))


def claude_turns(events_of):
    """Play the whole script against `answer`, the way Claude Code would."""
    script = claude.steps(Path("/project"))
    body = {
        "model": "opus",
        "stream": True,
        "system": [
            {"type": "text", "text": "x-anthropic-billing-header: 1"},
            {"type": "text", "text": "You are...", "cache_control": {"type": "ephemeral"}},
        ],
        "tools": [{"name": "Bash"}, {"name": "Read"}],
        "messages": [{"role": "user", "content": mark("project-memory")}],
    }
    turns = []
    while True:
        turns.append(copy.deepcopy(body))
        block = claude.answer(body, script)[1]["content_block"]
        if block["type"] == "text":
            return turns
        result = {"type": "tool_result", "tool_use_id": block["id"], "content": events_of(block["id"])}
        body["messages"] += [{"role": "assistant", "content": [block]}, {"role": "user", "content": [result]}]


class Waiting(unittest.TestCase):
    """Without these settings a Python that starts slowly looks like lost output of the MCP tool."""

    def test_both_agents_are_told_to_wait_for_the_mcp_server(self):
        for agent in (claude, codex):
            with tempfile.TemporaryDirectory() as folder, mock.patch.object(agent, "launch") as launch:
                with self.assertRaises(ProbeFailed):
                    agent.probe(Path("agent"), Path(folder))
                if agent is claude:
                    self.assertEqual(launch.call_args[1]["MCP_CONNECTION_NONBLOCKING"], "false")
                    self.assertEqual(launch.call_args[1]["MCP_CONNECT_TIMEOUT_MS"], "30000")
                else:
                    config = (Path(folder) / "home" / ".codex" / "config.toml").read_text()
                    self.assertIn("required = true", config.partition("[mcp_servers.probe]")[2])


class Claude(unittest.TestCase):
    def test_every_step_is_asked_for_once_and_its_output_measured(self):
        turns = claude_turns(lambda id_: LINES)
        self.assertEqual(len(turns), len(claude.steps(Path("/project"))) + 1)
        facts = claude.read(turns)
        self.assertEqual(set(facts.returned.values()), {len(LINES)})
        self.assertTrue(facts.arrived["shell"] and facts.arrived["mcp"] and facts.arrived["cache"])
        self.assertTrue(facts.arrived["project-memory"])
        self.assertFalse(facts.arrived["nested-memory"])

    def test_a_failed_tool_call_does_not_count_as_output(self):
        facts = claude.read(claude_turns(lambda id_: "No such tool" if "mcp" in id_ else LINES))
        self.assertTrue(facts.arrived["shell"])
        self.assertFalse(facts.arrived["mcp"])

    def test_the_cache_survives_moving_markers_but_not_edited_history(self):
        turns = claude_turns(lambda id_: LINES)
        turns[0]["messages"][0]["content"] = [
            {"type": "text", "text": mark("project-memory"), "cache_control": {"type": "ephemeral"}}
        ]
        turns[1]["system"][0]["text"] = "x-anthropic-billing-header: 2"
        self.assertTrue(claude.read(turns).arrived["cache"])
        turns[-1]["messages"][0]["content"] = "rewritten"
        self.assertFalse(claude.read(turns).arrived["cache"])

    def test_a_cache_that_was_turned_off_is_noticed(self):
        turns = claude_turns(lambda id_: 'Text about "cache_control": {} does not count.')
        for turn in turns:
            del turn["system"][1]["cache_control"]
        self.assertFalse(claude.read(turns).arrived["cache"])


class Codex(unittest.TestCase):
    def test_tools_are_found_in_both_places(self):
        older = {"tools": [{"type": "function", "name": "exec_command"}, {"type": "web_search"}], "input": []}
        self.assertEqual(codex.tools(older), {"exec_command": "function", "web_search": "web_search"})
        inner = [
            {"type": "namespace", "name": "functions", "tools": [{"type": "custom", "name": "exec"}]},
            {"type": "namespace", "name": "clock", "tools": [{"type": "function", "name": "sleep"}]},
        ]
        newer = {"input": [{"type": "additional_tools", "tools": inner}]}
        self.assertEqual(codex.tools(newer), {"exec": "custom", "clock.sleep": "function"})

    def test_calls_take_the_form_the_version_offers(self):
        self.assertEqual(codex.call("shell-6K", {"exec": "custom"})["type"], "custom_tool_call")
        old = codex.call("shell-6K", {"exec_command": "function"})
        self.assertEqual((old["name"], json.loads(old["arguments"])), ("exec_command", {"cmd": "seq 1 1500"}))

    def test_the_mcp_tool_is_called_under_the_name_the_version_gave_it(self):
        def called(**offered):
            call = codex.call("mcp-6K", {"exec_command": "function", **offered})
            return call.get("namespace"), call["name"]

        self.assertEqual(called(mcp__probe__print_lines="function"), (None, "mcp__probe__print_lines"))  # 0.117.0
        for space in ("mcp__probe__", "mcp__probe"):  # 0.121.0 and 0.136.0
            self.assertEqual(called(**{f"{space}.print_lines": "function"}), (space, "print_lines"))
        self.assertEqual(called(), ("mcp__probe", "print_lines"))  # 0.180.0 with gpt-5.5

    def test_outputs_are_measured_as_text_or_as_parts(self):
        body = {"model": "sol", "stream": True, "tools": [{"type": "function", "name": "exec_command"}], "input": []}
        turns = []
        while True:
            turns.append(copy.deepcopy(body))
            item = codex.answer(body)[1]["item"]
            if item["type"] == "message":
                break
            output = json.dumps(LINES) if "mcp" in item["call_id"] else [{"type": "input_text", "text": LINES}]
            body["input"] += [item, {"type": "function_call_output", "call_id": item["call_id"], "output": output}]
        facts = codex.read(turns)
        self.assertEqual(facts.returned["shell-24K"], len(LINES))
        self.assertTrue(facts.arrived["shell"] and facts.arrived["mcp"] and facts.arrived["cache"])
