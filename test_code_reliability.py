"""Offline Code Mode integration tests with real SDK parts and disposable projects."""
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

_DATA = tempfile.TemporaryDirectory(prefix="gd_p0_")
os.environ["APPDATA"] = _DATA.name

from google.genai import types
from gd_core.code_agent import CodeAgentSession
from gd_core.coding_tools import configure_code_mode, get_registry
from gd_core.terminal import ExecutionPolicy


def response(*parts):
    return types.GenerateContentResponse(candidates=[
        types.Candidate(content=types.Content(role="model", parts=list(parts)))
    ])


def call(name, args, identifier=None, signature=None):
    return types.Part(function_call=types.FunctionCall(name=name, args=args, id=identifier),
                      thought_signature=signature)


class Models:
    def __init__(self, rounds, fallback=False):
        self.rounds = iter(rounds)
        self.requests = []
        self.fallback = fallback

    def generate_content_stream(self, **kwargs):
        if self.fallback:
            raise OSError("stream unavailable")
        self.requests.append(kwargs["contents"])
        return iter(next(self.rounds))

    def generate_content(self, **kwargs):
        if not self.fallback:
            raise AssertionError("unexpected retry")
        self.requests.append(kwargs["contents"])
        result, = next(self.rounds)
        return result


class CodeReliability(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="gd_fixture_")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "project"
        self.root.mkdir()
        self.main = self.root / "main.py"
        self.other = self.root / "prices.py"
        self.main.write_bytes(b"from prices import total\r\nprint(total(2))\r\n")
        self.other.write_bytes(b"def total(n):\n    return n * 3")
        self.prompts = []
        self.allow = False
        self.ctx = configure_code_mode(str(self.root), {
            "permission_mode": "supervised", "fresh_terminals": True,
        }, approval_callback=self.approve)
        self.addCleanup(self.ctx.terminals.close)

    def approve(self, title, details):
        self.prompts.append((title, details))
        return self.allow

    def execute(self, name, **args):
        return get_registry().execute(name, args, self.ctx)

    def session(self, models):
        return CodeAgentSession(SimpleNamespace(models=models), context=self.ctx)

    def test_stream_and_fallback_signed_parallel_then_sequential_and_resume(self):
        before = {p: p.read_bytes() for p in self.root.iterdir()}
        first = [
            types.Part(text="Looking ", thought_signature=b"\xff\x00"),
            call("read_file", {"file_path": "main.py"}, "one", b"\x81\x00\xfe"),
            types.Part(text="private", thought=True, thought_signature=b"\x80"),
            types.Part(text="up. "),
            call("read_file", {"file_path": "prices.py"}, "two"),
            types.Part(thought_signature=b"\x00\xff"),
        ]
        second = [call("relevant_files", {"query": "total"}, signature=b"\xfe\x01")]
        for fallback in (False, True):
            with self.subTest(fallback=fallback):
                chunks = [response(*first)] if fallback else [response(p) for p in first]
                models = Models([chunks, [response(*second)], [response(types.Part(text="Done"))]], fallback)
                session = self.session(models)
                answer = session.execute_turn("Where is total used?", read_only=True)
                self.assertEqual(answer, "Looking up. Done")
                self.assertEqual(len(models.requests), 3)
                turns = models.requests[-1]
                self.assertIn("prices.py", turns[0].parts[0].text)
                self.assertEqual(turns[1].parts, first)
                self.assertEqual([c.role for c in turns], ["user", "model", "user", "model", "user"])
                results = [p.function_response for p in turns[2].parts]
                self.assertEqual([r.id for r in results], ["one", "two"])
                self.assertIn("from prices import total", results[0].response["content"])
                self.assertIn("def total", results[1].response["content"])
                self.assertEqual(turns[3].parts, second)
                self.assertIsNone(turns[4].parts[0].function_response.id)
                self.assertIn("prices.py", str(turns[4].parts[0].function_response.response))
                saved = session.checkpoints.load(session.task_id)
                self.assertEqual(saved["status"], "completed")
                again = Models([[response(types.Part(text="continued"))]])
                resumed = self.session(again)
                resumed.resume_checkpoint(saved)
                self.assertEqual(resumed.execute_turn("Continue", read_only=True), "continued")
                self.assertEqual(again.requests[0][:5], turns)
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.iterdir()})
        self.assertFalse(self.prompts)

    def test_invalid_request_is_not_retried_as_nonstreaming(self):
        from google.genai.errors import ClientError
        from unittest.mock import Mock

        models = Mock()
        models.generate_content_stream.side_effect = ClientError(
            400, {"error": {"message": "missing thought_signature"}})
        session = self.session(models)
        answer = session.execute_turn("inspect", read_only=True)
        models.generate_content.assert_not_called()
        self.assertIn("missing thought_signature", answer)
        self.assertEqual(session.checkpoints.load(session.task_id)["status"], "failed")

    def test_preapproval_checks_the_resolved_edit_target(self):
        self.ctx.policy.approved_patterns = ["drafts/*"]
        (self.root / "drafts").mkdir()
        before = self.main.read_bytes()
        for args in ({"file_path": "drafts/../main.py"},
                     {"file_path": "main.py", "source_path": "drafts/a"}):
            result = self.execute("write_file", content="unexpected", **args)
            self.assertEqual(result["status"], "FAILURE")
            self.assertEqual(self.main.read_bytes(), before)
        self.assertFalse(self.ctx.workspace.tracker.changes)
        self.assertEqual(self.execute("create_file", file_path="drafts/a", content="ok")["status"], "SUCCESS")

    def test_move_requires_destination_approval_and_verified_undo_snapshot(self):
        self.ctx.policy.approved_patterns = ["drafts/*"]
        source = self.root / "drafts" / "new.py"
        source.parent.mkdir()
        source.write_bytes(b"original")
        args = dict(source_path="drafts/new.py", destination_path="published.py")
        self.assertEqual(self.execute("move_file", **args)["status"], "FAILURE")
        self.assertEqual(source.read_bytes(), b"original")
        self.allow = True
        self.assertEqual(self.execute("move_file", **args)["status"], "SUCCESS")
        tracker = self.ctx.workspace.tracker
        moved = tracker.changes[0]
        Path(moved.snapshot).write_bytes(b"corrupt")
        self.assertEqual(tracker.undo(moved.id)["status"], "FAILURE")
        self.assertFalse(source.exists())
        self.assertEqual((self.root / "published.py").read_bytes(), b"original")
        Path(moved.snapshot).write_bytes(b"original")
        self.assertEqual(tracker.undo(moved.id)["status"], "SUCCESS")
        self.assertEqual(source.read_bytes(), b"original")
        self.assertFalse((self.root / "published.py").exists())

    def test_cancel_during_edit_approval_keeps_bytes_and_signed_result(self):
        stop = threading.Event()
        before = self.main.read_bytes()
        def approve(*_):
            stop.set()
            return True
        self.ctx.policy.approval_callback = approve
        part = call("write_file", {"file_path": "main.py", "content": "new"}, "a", b"\xff")
        session = self.session(Models([[response(part)]]))
        session.execute_turn("edit", stop_event=stop)
        saved = session.checkpoints.load(session.task_id)
        self.assertEqual(saved["status"], "paused")
        self.assertEqual(self.main.read_bytes(), before)
        self.assertFalse(self.ctx.workspace.tracker.changes)
        self.assertEqual(types.Part.model_validate(saved["history"][1]["provider_content"]["gemini"][0]), part)
        self.assertEqual(saved["history"][2]["tool_call_id"], "a")
        self.assertEqual(json.loads(saved["history"][2]["content"])["status"], "FAILURE")

    def test_cli_switch_keeps_signed_history_in_its_project(self):
        from code_cli import launch_coding_cli
        from gd_core.translations import get_text

        other = self.root.parent / "second"
        other.mkdir()
        signed = call("read_file", {"file_path": "prices.py"}, "read", b"\xff")
        models = Models([[response(signed)], [response(types.Part(text="first answer"))],
                         [response(types.Part(text="second answer"))], [response(types.Part(text="back"))]])
        commands = ["inspect", f"/cd {other}", "new project", f"/cd {self.root}", "continue", "/exit"]
        with patch("builtins.input", side_effect=commands), patch("builtins.print") as output:
            launch_coding_cli(SimpleNamespace(models=models), start_dir=self.root)
        self.assertEqual(output.call_args_list[0].args, (get_text("code_wip_warning", "en"),))
        self.assertEqual(len(models.requests[2]), 1)
        self.assertEqual(models.requests[3][1].parts, [signed])
        self.assertNotIn("second answer", str(models.requests[3]))

    def test_terminal_output_is_scoped_to_workspace(self):
        self.allow = True
        result = self.execute("run_terminal_command", command=sys.executable, args=["-c", "print(42)"])
        self.assertEqual(result["returncode"], 0)
        other = self.root.parent / "second"
        other.mkdir()
        ctx = configure_code_mode(str(other))
        self.addCleanup(ctx.terminals.close)
        read = get_registry().execute("read_terminal_output", {"session_id": result["session_id"]}, ctx)
        self.assertEqual(read["status"], "FAILURE")

    def test_no_retry_after_partial_response(self):
        class Broken:
            def generate_content_stream(self, **kwargs):
                yield response(types.Part(text="started"))
                raise OSError("stream interrupted")

            def generate_content(self, **kwargs):
                raise AssertionError("replayed partial response")

        session = self.session(Broken())
        self.assertIn("stream interrupted", session.execute_turn("inspect"))
        self.assertEqual(session.checkpoints.load(session.task_id)["status"], "failed")
        self.assertEqual(len(session.history), 1)

    def test_edit_previews_reject_approve_undo_and_stale_undo(self):
        original = self.other.read_bytes()
        edit = dict(file_path="prices.py", target_block="n * 3", replacement_block="n * 4")
        self.assertEqual(self.execute("edit_file", **edit)["status"], "FAILURE")
        self.assertEqual(original, self.other.read_bytes())
        self.assertFalse(self.ctx.workspace.tracker.changes)
        preview = self.prompts[-1][1]
        self.assertIn("-    return n * 3\n", preview)
        self.assertIn("+    return n * 4\n", preview)
        self.allow = True
        change = self.execute("edit_file", **edit)
        self.assertEqual(change["status"], "SUCCESS")
        self.assertIn(change["diff"], preview)
        self.assertEqual(self.other.read_bytes(), original.replace(b"3", b"4"))
        self.assertEqual(self.execute("undo_change", change_id=change["change_id"])["status"], "SUCCESS")
        self.assertEqual(self.other.read_bytes(), original)
        change = self.execute("edit_file", **edit)
        self.other.write_bytes(b"external")
        self.assertEqual(self.execute("undo_change", change_id=change["change_id"])["status"], "FAILURE")
        self.assertEqual(self.other.read_bytes(), b"external")

    def test_terminal_permissions_output_and_stop(self):
        args = ["-c", "import sys;print('out');print('err',file=sys.stderr);sys.exit(7)"]
        self.assertTrue(self.execute("run_terminal_command", command=sys.executable, args=args)["permission_denied"])
        self.assertIn("sys.exit(7)", self.prompts[-1][1])
        self.allow = True
        result = self.execute("run_terminal_command", command=sys.executable, args=args)
        self.assertEqual(result["returncode"], 7)
        self.assertIn("out", result["output"])
        self.assertIn("[stderr] err", result["output"])
        sid = self.execute("start_terminal", command=sys.executable,
                           args=["-c", "import time;time.sleep(15)"])["session_id"]
        self.assertEqual(self.execute("stop_terminal", session_id=sid)["status"], "SUCCESS")
        result = self.ctx.terminals.wait(sid, 4)
        self.assertFalse(result["running"])
        self.assertEqual(self.ctx.terminals.read_output(sid)["message"], "stopped")

    def test_boundaries_and_secret_filtering(self):
        (self.root.parent / "outside.txt").write_text("sentinel")
        (self.root / ".env").write_text("sentinel")
        for path in ("../outside.txt", ".env", "missing.py"):
            result = self.execute("read_file", file_path=path)
            self.assertEqual(result["status"], "FAILURE")
            self.assertNotIn("sentinel", str(result))
        self.assertFalse(self.execute("search_code", query="sentinel")["matches"])
        self.assertEqual(self.execute("search_code", query="[")["status"], "FAILURE")
        for command in ("type .env", "type ../outside.txt"):
            self.assertFalse(ExecutionPolicy().authorize_command(command)[0], command)

    def test_parallel_supervised_changes_and_rejection_are_per_file(self):
        original = {p: p.read_bytes() for p in (self.main, self.other)}
        edits = [
            call("edit_file", dict(file_path="main.py", target_block="total(2)",
                                   replacement_block="total(4)"), "a", b"\x00\xfa"),
            call("write_file", dict(file_path="prices.py", content="def total(n):\n    return n * 4"), "b"),
        ]
        for approved in (False, True):
            self.allow = approved
            self.prompts.clear()
            models = Models([[response(*edits)], [response(types.Part(text="finished"))]])
            session = self.session(models)
            session.execute_turn("Update both files")
            results = [p.function_response.response for p in models.requests[-1][-1].parts]
            self.assertEqual(len(self.prompts), 2)
            self.assertEqual([r["status"] for r in results], ["SUCCESS" if approved else "FAILURE"] * 2)
            if not approved:
                self.assertEqual({p: p.read_bytes() for p in original}, original)
                self.assertFalse(self.ctx.workspace.tracker.changes)
                continue
            self.assertEqual(self.main.read_bytes(), original[self.main].replace(b"2", b"4"))
            self.assertEqual(self.other.read_bytes(), original[self.other].replace(b"3", b"4"))
            for result, (_, preview) in zip(results, self.prompts):
                self.assertIn(result["diff"], preview)
                self.assertEqual(self.execute("reject_change", change_id=result["change_id"])["status"], "SUCCESS")
            self.assertEqual({p: p.read_bytes() for p in original}, original)

    def test_external_edit_during_approval(self):
        def approve(*_):
            self.main.write_bytes(b"saved by editor")
            return True

        self.ctx.policy.approval_callback = approve
        result = self.execute("write_file", file_path="main.py", content="approved")
        self.assertEqual(result["status"], "FAILURE")
        self.assertEqual(self.main.read_bytes(), b"saved by editor")

    def test_stream_cancel_does_not_execute_partial_turn_or_fallback(self):
        stop = threading.Event()

        class Cancel:
            def generate_content_stream(self, **kwargs):
                yield response(call("create_file", {"file_path": "new.py", "content": "no"}))
                stop.set()
                raise OSError("cancelled")

            def generate_content(self, **kwargs):
                raise AssertionError("cancelled turn retried")

        self.allow = True
        session = self.session(Cancel())
        self.assertEqual(session.execute_turn("cancel", stop_event=stop), "Stopped by user.")
        self.assertFalse((self.root / "new.py").exists())
        self.assertFalse(self.prompts)
        saved = session.checkpoints.load(session.task_id)
        self.assertEqual(saved["status"], "paused")
        self.assertEqual([m["role"] for m in saved["history"]], ["user"])

    def test_agent_stop_cancels_running_command_and_skips_remaining_edit(self):
        stop = threading.Event()
        self.allow = True
        run = call("run_terminal_command", {
            "command": sys.executable,
            "args": ["-u", "-c", "import time;print('ready');time.sleep(10)"],
        }, "run", b"\x82")
        write = call("create_file", {"file_path": "never.py", "content": "no"}, "edit")
        session = self.session(Models([[response(run, write)]]))
        session.on_event = lambda e: stop.set() if e["type"] == "terminal_output" else None
        session.execute_turn("stop", stop_event=stop)
        saved = session.checkpoints.load(session.task_id)
        self.assertEqual(saved["status"], "paused")
        self.assertFalse((self.root / "never.py").exists())
        results = [json.loads(m["content"]) for m in saved["history"] if m["role"] == "tool"]
        self.assertEqual([r["status"] for r in results], ["FAILURE", "FAILURE"])
        self.assertEqual(results[0]["message"], "stopped")
        self.assertIn("ready", results[0]["output"])
        self.assertFalse(results[0]["running"])

    def test_read_only_rejects_command_and_edit_without_prompt(self):
        self.allow = True
        models = Models([[response(
            call("create_file", {"file_path": "no.py", "content": "no"}),
            call("run_terminal_command", {"command": "echo nope"}),
        )], [response(types.Part(text="done"))]])
        self.session(models).execute_turn("review", read_only=True)
        parts = models.requests[-1][-1].parts
        self.assertEqual([p.function_response.response["status"] for p in parts], ["FAILURE"] * 2)
        self.assertFalse(self.prompts)
        self.assertFalse(self.ctx.terminals.sessions)
        self.assertFalse((self.root / "no.py").exists())

    def test_legacy_call_part_and_signed_seed(self):
        signed = call("list_files", {}, "original", b"\x80\xfe")
        history = [
            {"role": "user", "content": "list"},
            {"role": "assistant", "tool_calls": [{"name": "list_files", "id": "original",
                "provider_part": signed.model_dump(mode="json", exclude_none=True)}]},
            {"role": "tool", "name": "list_files", "tool_call_id": "original", "content": "{}"},
        ]
        models = Models([[response(types.Part(text="ok"))]])
        session = CodeAgentSession(SimpleNamespace(models=models), context=self.ctx, seed_messages=history)
        session.execute_turn("continue")
        self.assertEqual(models.requests[0][1].parts, [signed])
        self.assertEqual(models.requests[0][2].parts[0].function_response.id, "original")

    def test_links_cannot_leak_into_analysis_or_undo(self):
        outside = self.root.parent / "outside.py"
        outside.write_bytes(b"def sentinel(): pass")
        try:
            (self.root / "AGENTS.md").symlink_to(outside)
            (self.root / "link.py").symlink_to(outside)
        except OSError as exc:
            self.skipTest(f"Cannot create test links: {exc}")
        self.assertNotIn("sentinel", self.session(Models([])).system_instruction)
        self.assertFalse(self.execute("search_code", query="sentinel")["matches"])
        self.execute("index_project")
        self.assertNotIn("link.py", str(self.execute("relevant_files", query="sentinel")))
        change = self.ctx.workspace.write_file("main.py", "def sentinel(): pass")
        self.main.unlink()
        self.main.symlink_to(outside)
        self.assertEqual(self.ctx.workspace.tracker.undo(change["change_id"])["status"], "FAILURE")
        self.assertTrue(self.main.is_symlink())
        self.assertEqual(outside.read_bytes(), b"def sentinel(): pass")

    def test_terminal_environment_and_explicit_paths(self):
        self.allow = True
        with patch.dict(os.environ, {"PYTHON_API_KEY": "sentinel"}):
            result = self.execute("run_terminal_command", command=sys.executable,
                                  args=["-c", "import os;print(os.getenv('PYTHON_API_KEY'))"])
        self.assertEqual(result["returncode"], 0)
        self.assertEqual(result["output"].strip(), "None")
        for operand in (".env", "../other", str(self.root.parent / "outside.txt")):
            result = self.execute("run_terminal_command", command="type", args=[operand])
            self.assertTrue(result["permission_denied"])
        self.assertEqual(len(self.prompts), 1)
        self.assertFalse(ExecutionPolicy().authorize_command("python -c pass")[0])

    def test_continue_preserves_signed_turn_and_read_only_policy(self):
        from gd_core.code_commands import CodeCommandRouter

        first = call("list_files", {}, "list", b"\x00\x81")
        session = self.session(Models([[response(first)]]))
        session.execute_turn("review", max_rounds=1, read_only=True)
        self.assertEqual(session.checkpoints.latest()["status"], "paused")
        models = Models([[response(call("create_file", {"file_path": "oops", "content": "x"}))],
                         [response(types.Part(text="done"))]])
        resumed = self.session(models)
        self.allow = True
        command = CodeCommandRouter(resumed).route("/continue")
        resumed.execute_turn(command.prompt, read_only=command.read_only, plan_only=command.plan_only)
        self.assertEqual(models.requests[0][1].parts, [first])
        self.assertEqual(models.requests[0][2].parts[0].function_response.id, "list")
        self.assertFalse((self.root / "oops").exists())
        self.assertFalse(self.prompts)
        self.assertTrue(command.read_only)

    def test_planning_resume_and_checkpoint_save_failure(self):
        from gd_core.code_commands import CodeCommandRouter

        session = self.session(Models([[response(call("list_files", {}))]]))
        session.execute_turn("plan", max_rounds=1, plan_only=True)
        command = CodeCommandRouter(session).route("/continue")
        self.assertTrue(command.plan_only)
        self.assertFalse(command.read_only)
        events = []
        session.on_event = events.append
        with patch.object(session.checkpoints, "save", side_effect=OSError("disk full")):
            session._checkpoint("completed")
        self.assertEqual([e["status"] for e in events], ["save failed"])

    def test_empty_response_is_not_success(self):
        session = self.session(Models([[]]))
        result = session.execute_turn("inspect")
        self.assertIn("Provider request failed", result)
        self.assertEqual(session.checkpoints.load(session.task_id)["status"], "failed")


if __name__ == "__main__":
    unittest.main(verbosity=2)
