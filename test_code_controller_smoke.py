"""Small offline smoke check for the UI-free Code Mode controller."""

from __future__ import annotations

import atexit
import os
import queue
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

_TEMP = tempfile.TemporaryDirectory(prefix="gd_controller_smoke_")
atexit.register(_TEMP.cleanup)
os.environ["APPDATA"] = _TEMP.name

from gd_core.code_controller import CodeModeController
from gd_core.conversations import ConversationStore


class FakeProvider:
    name = "fake"

    def __init__(self, _client, model):
        self.model = model

    def stream(self, _history, _tools, _instruction, _stop_event=None):
        yield {"type": "text", "text": "Hello "}
        yield {"type": "text", "text": "world"}


class OpLog:
    def __init__(self):
        self.items = []
        self.lock = threading.Lock()

    def __call__(self, op, payload):
        with self.lock:
            self.items.append((op, payload))

    def matching(self, op):
        with self.lock:
            return [payload for name, payload in self.items if name == op]


def test_code_controller_smoke():
    with tempfile.TemporaryDirectory(prefix="gd_controller_project_") as folder:
        root = Path(folder)
        attachment = root / "attachment.txt"
        attachment.write_text("attached content", encoding="utf-8")
        store = ConversationStore(Path(_TEMP.name) / "history")
        ops = OpLog()
        scheduled = queue.Queue()
        approvals = []

        def drain_until(predicate, timeout=5):
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                while True:
                    try:
                        scheduled.get_nowait()()
                    except queue.Empty:
                        break
                if predicate():
                    return
                time.sleep(0.01)
            raise AssertionError("Timed out waiting for controller callbacks")

        with patch("gd_core.code_agent.GeminiProvider", FakeProvider):
            controller = CodeModeController(
                object(),
                start_dir=root,
                store=store,
                settings={"auto_index": False},
                send_op=ops,
                schedule=scheduled.put,
                approval_callback=lambda title, details: approvals.append((title, details)) or True,
            )
            try:
                assert controller.conv["is_project"] is True
                assert controller.conv["workspace"] == str(root.resolve())
                assert ops.matching("state")[-1]["rows"]
                archived = store.create_conversation("code", title="Archived", is_project=False)
                store.set_status(archived["id"], "archived")
                assert archived["id"] not in {row["id"] for row in ops.matching("state")[-1]["rows"]}
                controller.show_archived = True
                controller._emit_state()
                assert archived["id"] in {row["id"] for row in ops.matching("state")[-1]["rows"]}
                controller.show_archived = False

                controller.set_permission("supervised")
                controller.set_skills(["user:smoke"])
                controller.new_chat()
                assert controller.conv["project_id"]
                assert controller.conv["permission_mode"] == "supervised"
                assert controller.active_skills == ["user:smoke"]

                created = controller.new_file("notes.txt")
                assert created["status"] == "SUCCESS"
                opened = controller.open_file("notes.txt")
                saved = controller.save_file("notes.txt", "hello\n", opened["hash"])
                assert saved["status"] == "SUCCESS"
                assert "+hello" in controller.show_diff(saved["change_id"])["diff"]
                assert controller.search_files("notes") == ["notes.txt"]
                controller.accept_change(created["change_id"])
                controller.reject_change(saved["change_id"])
                assert controller.context.workspace.read_text("notes.txt") == ""

                controller.submit("/status")
                assert ops.matching("append")[-1]["role"] == "system"
                controller.submit("Say hello", [str(attachment)])
                drain_until(lambda: not controller.is_busy)
                finished = ops.matching("stream_finish")[-1]
                assert finished == {"text": "Hello world", "markdown": True, "append": False}
                conversation = store.load_conversation(controller.conv["id"])
                assert conversation["messages"][0]["role"] == "user"
                assert "Attached file:" in conversation["messages"][0]["content"]
                assert conversation["messages"][-1] == {"role": "assistant", "content": "Hello world"}

                def fail_turn(*_args, **_kwargs):
                    raise RuntimeError("smoke failure")

                controller.session.execute_turn = fail_turn
                controller.submit("Fail cleanly")
                drain_until(lambda: not controller.is_busy)
                failure = ops.matching("stream_finish")[-1]
                assert failure["append"] is True
                assert "smoke failure" in failure["text"]
                assert store.load_conversation(controller.conv["id"])["messages"][-1]["content"] == failure["text"]
                assert ops.matching("activity")[-1]["error"] is True

                other = root / "other"
                other.mkdir()
                controller.submit(f"/cd {other}")
                assert controller.conv["workspace"] == str(other.resolve())

                command = f'"{sys.executable}" -c "print(\'terminal-ok\')"'
                controller.run_terminal(command)
                drain_until(lambda: any(
                    payload.get("returncode") == 0 and not payload.get("running")
                    for payload in ops.matching("terminal")
                ))
                assert approvals
                assert any("terminal-ok" in payload.get("text", "") for payload in ops.matching("terminal"))

                previous = controller.terminals
                sid = next(iter(previous.sessions))
                controller.set_workspace(str(root))
                assert controller.terminals.read_output(sid)["status"] == "FAILURE"
                count = len(ops.matching("terminal"))
                controller._emit_terminal(sid, "late output")
                assert len(ops.matching("terminal")) == count
                controller.set_workspace(str(other))
                assert controller.terminals is previous
                assert "terminal-ok" in controller.terminals.read_output(sid)["output"]

                def broken_approval(*_):
                    raise RuntimeError("dialog unavailable")

                controller.approval_callback = broken_approval
                assert not controller.request_approval("Write", "notes.txt")
                drain_until(lambda: any("dialog unavailable" in p["text"] for p in ops.matching("activity")))

                controller.submit("/exit")
                assert ops.matching("exit")
            finally:
                controller.shutdown()


if __name__ == "__main__":
    test_code_controller_smoke()
    print("CodeModeController smoke ok")
