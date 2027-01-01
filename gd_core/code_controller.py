"""UI-free Code Mode controller shared by desktop Code Mode windows."""

from __future__ import annotations

import hashlib
import os
import threading
from copy import deepcopy
from pathlib import Path
from typing import Any, Callable

from gd_core.attachments import display_summary, load_binary_parts, prepare_message
from gd_core.code_agent import CodeAgentSession
from gd_core.code_commands import CodeCommandRouter, CommandResult
from gd_core.code_settings import PERMISSION_LABEL_KEYS, normalize_code_settings, permission_mode_label
from gd_core.coding_tools import configure_code_mode, get_registry, set_extra_dirs
from gd_core.conversations import ConversationStore
from gd_core.project import inspect_project
from gd_core.task_state import CheckpointStore, TaskPlan
from gd_core.translations import get_text


class CodeModeController:
    """Own Code Mode sessions and expose UI updates through small operations."""

    def __init__(
        self,
        client,
        model="gemini-3.5-flash-lite",
        *,
        start_dir=None,
        debug=False,
        lang="en",
        conversation_id=None,
        store=None,
        settings=None,
        send_op=None,
        schedule=None,
        approval_callback=None,
    ):
        self.client = client
        self.model = model
        self.start_dir = Path(start_dir).expanduser() if start_dir else None
        self.debug = debug
        self.lang = lang
        self.store = store or ConversationStore()
        self.settings = normalize_code_settings(settings)
        self.approval_callback = approval_callback
        self._send_op = send_op or (lambda _op, _payload: None)
        self._schedule = schedule or (lambda callback: callback())
        self._send_lock = threading.RLock()
        self._state_lock = threading.RLock()
        self._stream_lock = threading.Lock()
        self._terminal_lock = threading.Lock()
        self._stream_timer: threading.Timer | None = None
        self._stream_active = False
        self._terminal_polls: dict[str, threading.Timer] = {}
        self._shutdown = False
        self.conv: dict[str, Any] | None = None
        self.extra_dirs: list[str] = []
        self.active_skills: list[str] = []
        self.is_busy = False
        self.show_archived = False
        self.stop_event: threading.Event | None = None
        self.stream_pieces: list[str] = []
        self.plan = TaskPlan()
        self.checkpoints: CheckpointStore | None = None
        self.session: CodeAgentSession | None = None
        self.context = None
        self.registry = None
        self.router: CodeCommandRouter | None = None
        self.terminals = None
        self._workspace_terminals = {}
        self.editor_path: Path | None = None
        self._overview = ""
        self._init_conversation(conversation_id)
        self._refresh_all()

    # ------------------------------------------------------------------ plumbing

    def _text(self, key: str) -> str:
        return get_text(key, self.lang)

    def _emit(self, op: str, payload: dict) -> None:
        with self._send_lock:
            if not self._shutdown:
                self._send_op(op, payload)

    def _post(self, callback: Callable[[], None]) -> None:
        self._schedule(callback)

    def _activity(self, text: str, error: bool = False) -> None:
        self._emit("activity", {"text": str(text), "error": bool(error)})

    def _fail(self, message: str) -> None:
        self._activity(message, True)
        self._emit("status", {"text": str(message)})

    def _append(self, role: str, content: str, markdown: bool) -> None:
        self._emit("append", {"role": role, "content": str(content), "markdown": bool(markdown)})

    def _set_busy(self, busy: bool) -> None:
        with self._state_lock:
            self.is_busy = bool(busy)
        self._emit("busy", {"busy": bool(busy)})
        self._emit_state()

    def _idle(self) -> bool:
        if self.is_busy:
            self._fail(self._text("code_busy_wait"))
            return False
        if self._shutdown:
            self._fail(self._text("code_cli_exiting"))
            return False
        return True

    def request_approval(self, title, details):
        if self.approval_callback is None:
            return False
        try:
            return bool(self.approval_callback(title, details))
        except Exception as exc:
            self._post(lambda error=str(exc): self._fail(f"{title}: {error}"))
            return False

    # -------------------------------------------------------------- configuration

    def _project_id(self) -> str:
        if not self.conv:
            return ""
        project_id = str(self.conv.get("project_id") or "")
        if not project_id and (self.conv.get("is_project") or "is_project" not in self.conv):
            project_id = self.conv["id"]
        return project_id

    def _permission_owner(self):
        if not self.conv:
            return None
        project_id = str(self.conv.get("project_id") or "")
        if project_id:
            project = self.store.load_conversation(project_id)
            if project is not None:
                return project
        return self.conv

    def _permission_mode(self) -> str:
        mode = str((self._permission_owner() or {}).get("permission_mode") or self.settings.get("permission_mode") or "project_autonomous")
        return mode if mode in PERMISSION_LABEL_KEYS else "project_autonomous"

    def _configure_session(self) -> None:
        workspace = str(self.conv.get("workspace") or self.settings.get("default_project_dir") or os.getcwd()) if self.conv else os.getcwd()
        if not Path(workspace).is_dir():
            workspace = os.getcwd()
        session_settings = {**self.settings, "permission_mode": self._permission_mode()}
        owner = self._permission_owner()
        if owner is not None and not owner.get("permission_mode"):
            owner["permission_mode"] = session_settings["permission_mode"]
            self.store.save_conversation(owner)
        self.checkpoints = CheckpointStore(workspace, session_settings.get("checkpoint_retention", 20))
        set_extra_dirs(self.extra_dirs)
        self.context = configure_code_mode(
            workspace,
            session_settings,
            approval_callback=self.request_approval,
            event_callback=self._queue_core_event,
            task_id=self.conv["id"] if self.conv else "project",
            workspace_terminals=self._workspace_terminals,
            checkpoints=self.checkpoints,
            plan=self.plan,
        )
        self.registry = get_registry()
        self.terminals = self.context.terminals
        self.session = CodeAgentSession(
            self.client,
            model=self.model,
            on_status=self._queue_agent_status,
            debug=self.debug,
            extra_dirs=self.extra_dirs,
            settings=session_settings,
            registry=self.registry,
            context=self.context,
            on_event=self._queue_core_event,
            task_id=self.context.task_id,
            checkpoints=self.checkpoints,
            plan=self.plan,
            approval_callback=self.request_approval,
            seed_messages=(self.conv or {}).get("messages") or [],
            skills=self.active_skills,
        )
        self.router = CodeCommandRouter(self.session, self.lang)

    def _init_conversation(self, conversation_id) -> None:
        if conversation_id:
            conv = self.store.load_conversation(conversation_id)
            if conv is not None:
                self._set_conversation(conv)
                return
        if self.start_dir and self.start_dir.is_dir():
            workspace = str(self.start_dir.resolve())
            for conv in self.store.list_conversations("code"):
                if conv.get("workspace") and Path(conv["workspace"]).resolve() == Path(workspace):
                    self._set_conversation(conv)
                    return
            conv = self.store.create_conversation(
                "code", title=Path(workspace).name or self._text("sidebar_new_project"),
                workspace=workspace, is_project=True,
            )
            conv["permission_mode"] = self.settings.get("permission_mode", "project_autonomous")
            self.store.save_conversation(conv)
            self._set_conversation(conv)
            return
        recent = self.store.list_conversations("code")
        if recent:
            self._set_conversation(recent[0])
            return
        workspace = str(self.start_dir.resolve()) if self.start_dir and self.start_dir.is_dir() else ""
        title = Path(workspace).name if workspace else self._text("code_new_chat")
        conv = self.store.create_conversation("code", title=title, workspace=workspace, is_project=bool(workspace))
        conv["permission_mode"] = self.settings.get("permission_mode", "project_autonomous")
        self.store.save_conversation(conv)
        self._set_conversation(conv)

    def _set_conversation(self, conv: dict[str, Any]) -> None:
        self.conv = conv
        self.extra_dirs = [str(path) for path in conv.get("extra_dirs") or []]
        self.active_skills = [str(item) for item in conv.get("skills") or []]
        self.plan = TaskPlan()
        self._configure_session()

    # --------------------------------------------------------------------- state

    def _change_items(self) -> list[dict[str, Any]]:
        return [
            {"id": change.id, "status": change.status, "operation": change.operation, "path": change.path, "diff": change.diff}
            for change in self.context.workspace.tracker.changes
        ]

    def _state(self) -> dict[str, Any]:
        return {
            "conversation": deepcopy(self.conv or {}),
            "rows": self.store.list_conversations("code", include_archived=self.show_archived),
            "workspace": str(self.context.workspace.root),
            "has_project": bool((self.conv or {}).get("workspace")),
            "permission": self._permission_mode(),
            "model": self.session.model,
            "settings": dict(self.settings),
            "plan": self.plan.to_dict(),
            "overview": self._overview,
            "changes": self._change_items(),
            "busy": self.is_busy,
        }

    def _emit_state(self) -> None:
        self._emit("state", self._state())

    def refresh_state(self) -> None:
        self._emit_state()

    def _build_overview(self) -> str:
        try:
            project = inspect_project(self.context.workspace.root)
            index = getattr(self.context.workspace, "_project_index", None)
            index_text = ""
            if index:
                summary = index.summary()
                index_text = f"\nIndex: {summary['files']} files, {summary['symbols']} symbols"
            text = project["summary"] + index_text + "\n\nCommands:\n" + "\n".join(f"- {item['label']}: {item['command']}" for item in project["commands"])
            if project.get("instructions"):
                text += "\n\nProject instructions loaded from GD_ASSISTANT.md / AGENTS.md."
            return text
        except Exception as exc:
            self._fail(str(exc))
            return str(exc)

    def _refresh_files(self) -> None:
        result = self.context.workspace.list_files(max_entries=5000)
        if result.get("status") != "SUCCESS":
            self._fail(result.get("message", "File listing failed."))
            return
        self._emit("files", {"paths": list(result.get("files") or [])})

    def _refresh_changes(self) -> None:
        self._emit("changes", {"items": self._change_items()})
        self._emit_state()

    def _refresh_plan(self) -> None:
        self._emit_state()

    def _refresh_overview(self) -> None:
        self._overview = self._build_overview()
        self._emit_state()

    def _refresh_skills(self) -> None:
        skills = [
            {"id": skill.id, "name": skill.name, "description": skill.description}
            for skill in self.session.skill_manager.discover()
        ]
        self._emit("skills", {"skills": skills, "active": list(self.active_skills)})

    def _refresh_transcript(self) -> None:
        messages = [
            {"role": str(message.get("role") or "assistant"), "content": str(message.get("content") or "")}
            for message in (self.conv or {}).get("messages") or []
        ]
        if not messages:
            messages.append({"role": "system", "content": self._text("code_welcome").format(workspace=self.context.workspace.root, model=self.model)})
        self._emit("transcript", {"messages": messages})

    def _refresh_all(self) -> None:
        self._overview = self._build_overview()
        self._emit_state()
        self._refresh_transcript()
        self._refresh_files()
        self._emit("changes", {"items": self._change_items()})
        self._refresh_skills()

    # -------------------------------------------------------------- conversations

    def load_conversation(self, conversation_id: str | None):
        if not self._idle():
            return
        if conversation_id is None:
            conv = self.store.create_conversation("code", title=self._text("code_new_chat"), workspace="")
        else:
            conv = self.store.load_conversation(conversation_id)
            if conv is None or conv.get("type") != "code":
                self._fail(f"Unknown Code conversation: {conversation_id}")
                return
        self._set_conversation(conv)
        self._refresh_all()

    def new_project(self, workspace: str):
        if not self._idle():
            return
        if not workspace:
            self._fail("Workspace cannot be empty.")
            return
        path = Path(workspace).expanduser()
        if not path.is_dir():
            self._fail(f"Workspace is not a directory: {workspace}")
            return
        workspace = str(path.resolve())
        conv = self.store.create_conversation(
            "code", title=path.name or self._text("sidebar_new_project"),
            workspace=workspace, is_project=True,
        )
        conv["permission_mode"] = self.settings.get("permission_mode", "project_autonomous")
        self.store.save_conversation(conv)
        self._set_conversation(conv)
        self._refresh_all()

    def new_chat(self):
        if not self._idle() or self.conv is None:
            return
        conv = self.store.create_conversation(
            "code",
            title=self._text("code_new_chat"),
            workspace=self.conv.get("workspace") or "",
            extra_dirs=list(self.extra_dirs),
            project_id=self._project_id(),
            is_project=False,
        )
        conv["permission_mode"] = self._permission_mode()
        conv["skills"] = list(self.active_skills)
        self.store.save_conversation(conv)
        self._set_conversation(conv)
        self._refresh_all()

    def _set_workspace(self, workspace: str) -> bool:
        if not workspace:
            self._fail("Workspace cannot be empty.")
            return False
        path = Path(workspace).expanduser()
        if not path.is_dir():
            self._fail(f"Workspace is not a directory: {workspace}")
            return False
        workspace = str(path.resolve())
        project_id = self._project_id()
        if project_id:
            project = self.store.load_conversation(project_id)
            if project:
                project["workspace"] = workspace
                self.store.save_conversation(project)
            for child in self.store.list_conversations("code", include_archived=True):
                if child.get("project_id") == project_id:
                    child["workspace"] = workspace
                    self.store.save_conversation(child)
        self.conv["workspace"] = workspace
        self.store.save_conversation(self.conv)
        self._set_conversation(self.conv)
        self._refresh_all()
        return True

    def set_workspace(self, path: str):
        if not self._idle():
            return
        if self._set_workspace(path):
            self._append("system", self._text("code_workspace_changed").format(workspace=path), False)

    def add_reference(self, path: str):
        if not path:
            self._fail("Reference directory cannot be empty.")
            return
        resolved = str(Path(path).expanduser().resolve())
        if not Path(resolved).is_dir():
            self._fail(f"Reference directory does not exist: {path}")
            return
        if resolved in self.extra_dirs:
            return
        self.extra_dirs.append(resolved)
        project_id = self._project_id()
        if project_id:
            for conversation in self.store.list_conversations("code", include_archived=True):
                if conversation["id"] == project_id or conversation.get("project_id") == project_id:
                    conversation["extra_dirs"] = list(self.extra_dirs)
                    self.store.save_conversation(conversation)
        self.conv["extra_dirs"] = list(self.extra_dirs)
        self.store.save_conversation(self.conv)
        set_extra_dirs(self.extra_dirs)
        self.session.extra_dirs = list(self.extra_dirs)
        self.session.rebuild_config()
        self._activity(self._text("code_refs_label") + " " + resolved)
        self._emit_state()

    def set_permission(self, mode: str):
        if mode not in PERMISSION_LABEL_KEYS:
            self._fail(f"Unknown permission mode: {mode}")
            return
        owner = self._permission_owner()
        if owner is not None:
            owner["permission_mode"] = mode
            self.store.save_conversation(owner)
        self.context.policy.mode = mode
        self.session.settings["permission_mode"] = mode
        self.session.rebuild_config()
        self._activity(self._text("code_permission") + ": " + permission_mode_label(mode, self.lang))
        self._emit_state()

    def set_skills(self, active_ids: list[str]):
        if not self._idle():
            return
        self.active_skills = list(active_ids)
        self.conv["skills"] = list(self.active_skills)
        self.store.save_conversation(self.conv)
        self.session.set_skills(self.active_skills)
        self._refresh_skills()
        self._emit_state()

    # ---------------------------------------------------------------- files/edits

    def open_file(self, path: str):
        try:
            content = self.context.workspace.read_text(str(path), allow_sensitive=True)
            digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
        except (OSError, ValueError) as exc:
            self._fail(str(exc))
            return None
        self.editor_path = Path(path)
        payload = {"path": str(path), "content": content, "hash": digest}
        self._emit("editor", payload)
        return payload

    def save_file(self, path: str, content: str, expected_hash: str | None):
        result = self.context.workspace.write_file(str(path), content, expected_hash)
        if result.get("status") != "SUCCESS":
            self._fail(result.get("message", "Save failed."))
            return result
        self._activity(self._text("code_saved") + ": " + str(path))
        self._refresh_changes()
        self._refresh_files()
        if self.editor_path and self._same_workspace_path(path, self.editor_path):
            self._emit("editor", {"path": str(path), "content": content, "hash": hashlib.sha256(content.encode("utf-8")).hexdigest()})
        return result

    def new_file(self, name: str):
        result = self.context.workspace.create_file(name, "")
        if result.get("status") != "SUCCESS":
            self._fail(result.get("message", "Could not create file."))
            return result
        path = self.context.workspace.safe_path(name, allow_sensitive=True)
        self.open_file(str(path))
        self._refresh_files()
        self._refresh_changes()
        return result

    def new_folder(self, name: str):
        result = self.context.workspace.create_directory(name)
        if result.get("status") != "SUCCESS":
            self._fail(result.get("message", "Could not create folder."))
            return result
        self._refresh_files()
        return result

    def search_files(self, query: str):
        query = query.strip()
        if not query:
            self._emit("search_results", {"matches": []})
            self._refresh_files()
            return []
        result = self.context.workspace.search_files(query, max_results=200)
        if result.get("status") != "SUCCESS":
            self._fail(result.get("message", "File search failed."))
            return []
        matches = list(result.get("matches") or [])
        self._emit("search_results", {"matches": matches})
        return matches

    def show_diff(self, change_id: str):
        change = self.context.workspace.tracker.get(change_id)
        if change is None:
            self._fail(f"Unknown change: {change_id}")
            return None
        self._emit("changes", {"items": self._change_items()})
        return {**change.to_dict(), "diff": change.diff or self._text("code_binary_change")}

    def _same_workspace_path(self, left: str | Path, right: str | Path) -> bool:
        try:
            return self.context.workspace.safe_path(left, allow_sensitive=True, allow_reference=True) == self.context.workspace.safe_path(right, allow_sensitive=True, allow_reference=True)
        except (OSError, ValueError):
            return False

    def _refresh_changed_editor(self, path: str) -> None:
        if self.editor_path and self._same_workspace_path(path, self.editor_path):
            self.open_file(path)

    def undo_change(self, change_id: str | None = None):
        changes = [change for change in self.context.workspace.tracker.changes if change.status not in {"rejected", "undone"}]
        if change_id is None:
            if not changes:
                self._activity(self._text("code_no_changes"))
                return None
            change_id = changes[-1].id
        result = self.context.workspace.tracker.undo(change_id)
        if result.get("status") != "SUCCESS":
            self._fail(result.get("message", "Undo failed."))
            return result
        self._activity(result.get("message", ""))
        self._refresh_changes()
        self._refresh_files()
        change = self.context.workspace.tracker.get(change_id)
        if change is not None:
            self._refresh_changed_editor(change.path)
        return result

    def accept_change(self, change_id: str):
        result = self.context.workspace.tracker.accept(change_id)
        if result.get("status") != "SUCCESS":
            self._fail(result.get("message", "Accept failed."))
            return result
        self._activity(result.get("message", ""))
        self._refresh_changes()
        self._refresh_files()
        return result

    def reject_change(self, change_id: str):
        return self.undo_change(change_id)

    # --------------------------------------------------------------- agent/events

    def _queue_core_event(self, event: dict[str, Any]) -> None:
        self._post(lambda: self._handle_core_event(event))

    def _queue_agent_status(self, message: str) -> None:
        self._post(lambda: (self._activity(message), self._emit("status", {"text": str(message)})))

    def _handle_core_event(self, event: dict[str, Any]) -> None:
        kind = event.get("type")
        if kind == "tool_start":
            self._activity(f"→ {event.get('tool')} {event.get('arguments')}")
        elif kind == "tool_end":
            tool = event.get("tool")
            result = event.get("result") or {}
            self._activity(f"← {tool}: {result.get('status')} {str(result.get('message', ''))[:300]}")
            if result.get("status") == "FAILURE":
                self._activity(str(result.get("message", "")), True)
            if tool in {"create_directory", "create_file", "write_file", "edit_file", "delete_file", "move_file", "rename_file"}:
                self._refresh_changes()
                self._refresh_files()
                arguments = event.get("arguments") or {}
                path = arguments.get("file_path") or arguments.get("destination_path") or arguments.get("source_path")
                if path:
                    self._refresh_changed_editor(str(path))
            if tool in {"run_terminal_command", "start_terminal", "git_status"}:
                session_id = result.get("session_id")
                if session_id:
                    self._emit_terminal(session_id, result=result)
        elif kind == "terminal_output":
            self._emit_terminal(str(event.get("session_id") or ""), str(event.get("text", "")))
        elif kind == "plan":
            self._refresh_plan()
        elif kind == "checkpoint":
            self._activity(f"Checkpoint: {event.get('status')}")
        elif kind == "decision":
            self._activity(f"Decision: {event.get('decision')}")

    def _persist_message(self, role: str, content: str) -> None:
        if not self.conv:
            return
        conversation_id = self.conv["id"]
        self.store.append_message(conversation_id, role, content)
        saved = self.store.load_conversation(conversation_id)
        if saved is not None:
            self.conv = saved

    def _schedule_stream_render(self) -> None:
        with self._stream_lock:
            if not self._stream_active or self._stream_timer is not None:
                return
            self._stream_timer = threading.Timer(0.05, self._render_stream_text)
            self._stream_timer.daemon = True
            self._stream_timer.start()

    def _render_stream_text(self) -> None:
        with self._stream_lock:
            self._stream_timer = None
            if not self._stream_active:
                return
            self._emit("stream_replace", {"text": "".join(self.stream_pieces)})

    def _start_agent(self, request_text: str, binary_paths, plan_only=False, read_only=False) -> None:
        self._set_busy(True)
        self.stop_event = threading.Event()
        self.stream_pieces.clear()
        with self._stream_lock:
            self._stream_active = True
        self._emit("status", {"text": self._text("code_agent_working")})
        self._emit("stream_begin", {})
        session = self.session
        stop_event = self.stop_event

        def on_text(piece: str) -> None:
            if piece:
                with self._stream_lock:
                    self.stream_pieces.append(piece)
                self._post(self._schedule_stream_render)

        def run_thread() -> None:
            had_error = False
            try:
                extra_parts = load_binary_parts(binary_paths, debug=self.debug) if binary_paths else None
                response = session.execute_turn(
                    request_text,
                    on_text=on_text,
                    stop_event=stop_event,
                    extra_parts=extra_parts,
                    plan_only=plan_only,
                    read_only=read_only,
                )
            except Exception as exc:
                response = self._text("code_execution_error").format(error=exc)
                had_error = True
            self._post(lambda: self._finish_agent(response, had_error, stop_event))

        threading.Thread(target=run_thread, daemon=True).start()

    def _finish_agent(self, response: str, had_error: bool, stop_event: threading.Event) -> None:
        with self._stream_lock:
            self._stream_active = False
            if self._stream_timer is not None:
                self._stream_timer.cancel()
                self._stream_timer = None
            stream_text = "".join(self.stream_pieces)
        if self._shutdown:
            return
        response = response or stream_text
        if stream_text:
            self._emit("stream_replace", {"text": stream_text})
        self._emit("stream_finish", {"text": response, "markdown": True, "append": not bool(stream_text)})
        if had_error:
            self._activity(response, True)
        if response:
            self._persist_message("assistant", response)
        if self.stop_event is stop_event:
            self.stop_event = None
        self._set_busy(False)
        self._emit("status", {"text": self._text("code_ready")})
        self._refresh_plan()
        self._refresh_changes()
        self._refresh_overview()

    def submit(self, prompt: str, files: list[str] | None = None):
        if not self._idle():
            return
        prompt = prompt.strip()
        files = list(files or [])
        if not prompt and not files:
            return
        plan_only = False
        read_only = False
        if prompt.startswith("/"):
            if prompt.casefold().startswith("/terminal "):
                result = CommandResult(action="terminal", command=prompt.partition(" ")[2].strip(), payload={"label": "/terminal"})
            else:
                result = self.router.route(prompt)
            if result.text:
                self._append("system", result.text, False)
            if result.action == "stop":
                self.stop()
            elif result.action == "exit":
                self._append("system", self._text("code_cli_exiting"), False)
                self._emit("exit", {})
                self.shutdown()
            elif result.action == "workspace":
                if result.payload.get("path") and Path(result.payload["path"]).is_dir():
                    self._set_workspace(result.payload["path"])
                else:
                    self._append("system", self._text("code_cli_cd_usage"), False)
            elif result.action == "terminal":
                self.run_terminal(result.command)
            if not result.prompt:
                return
            prompt = result.prompt
            plan_only = result.plan_only
            read_only = result.read_only
        display = prompt
        if files:
            display += "\n" + display_summary(files)
        request_text, binary_paths = prepare_message(prompt, files, debug=self.debug)
        self._append("user", display, False)
        self._persist_message("user", request_text)
        self._start_agent(request_text, binary_paths, plan_only=plan_only, read_only=read_only)

    def stop(self) -> None:
        if self.stop_event is not None:
            self.stop_event.set()
        self.stop_terminal()
        self._emit("status", {"text": self._text("status_stopping")})

    # -------------------------------------------------------------------- terminal

    def _emit_terminal(self, session_id: str, text: str = "", result=None, status: str | None = None) -> None:
        manager = self.context.terminals
        session = manager.sessions.get(session_id) if session_id else None
        if session_id and session is None:
            return  # Late output from a different workspace.
        if session is not None:
            status = status or session.status
            running = session.exit_code is None
            returncode = session.exit_code
        else:
            status = status or (result or {}).get("message") or self._text("code_terminal")
            running = bool((result or {}).get("running"))
            returncode = (result or {}).get("returncode")
        self._emit("terminal", {
            "session_id": session_id,
            "text": text,
            "status": status,
            "running": running,
            "returncode": returncode,
        })

    def _schedule_terminal_poll(self, manager, session_id: str) -> None:
        session = manager.sessions.get(session_id)
        if session is None or session.exit_code is not None:
            return
        with self._terminal_lock:
            if self._shutdown or session_id in self._terminal_polls:
                return
            timer = threading.Timer(0.12, self._poll_terminal, args=(manager, session_id))
            timer.daemon = True
            self._terminal_polls[session_id] = timer
            timer.start()

    def _poll_terminal(self, manager, session_id: str) -> None:
        with self._terminal_lock:
            self._terminal_polls.pop(session_id, None)

        def apply() -> None:
            if manager is not self.terminals:
                return
            result = manager.read_output(session_id)
            if result.get("status") != "SUCCESS":
                self._fail(result.get("message", "Could not read terminal output."))
                return
            self._emit_terminal(session_id, result=result)
            if result.get("running"):
                self._schedule_terminal_poll(manager, session_id)

        self._post(apply)

    def _terminal_started(self, manager, result: dict[str, Any]) -> None:
        if manager is not self.terminals:
            return
        if result.get("status") == "SUCCESS":
            session_id = result["session_id"]
            self._emit_terminal(session_id)
            self._schedule_terminal_poll(manager, session_id)
            return
        message = str(result.get("message", self._text("code_command_failed")))
        self._emit_terminal("", message + "\n", status=self._text("code_command_denied"))
        self._fail(message)

    def run_terminal(self, command: str) -> None:
        command = command.strip()
        if not command:
            self._fail(self._text("code_command_failed"))
            return
        manager = self.context.terminals
        if any(session.exit_code is None for session in manager.sessions.values()):
            self._fail(self._text("code_terminal_busy"))
            return
        workspace = self.context.workspace.root
        policy = self.context.policy
        timeout = int(self.settings.get("command_timeout", 120))
        self._emit_terminal("", f"\n$ {command}\n", status=self._text("code_starting"))

        def output(session_id: str, text: str) -> None:
            self._post(lambda: self._emit_terminal(session_id, text))

        def run() -> None:
            try:
                result = manager.start(
                    command,
                    workspace,
                    timeout,
                    policy=policy,
                    on_output=output,
                )
            except Exception as exc:
                result = {"status": "FAILURE", "message": str(exc)}
            self._post(lambda: self._terminal_started(manager, result))

        threading.Thread(target=run, daemon=True).start()

    def stop_terminal(self, session_id: str | None = None) -> None:
        manager = self.context.terminals
        if session_id is None:
            ids = [key for key, session in manager.sessions.items() if session.exit_code is None]
        else:
            ids = [session_id]
        for key in ids:
            result = manager.stop(key)
            if result.get("status") != "SUCCESS":
                self._fail(result.get("message", "Could not stop terminal."))
                continue
            self._emit_terminal(key, str(result.get("message", "")) + "\n")
            self._emit_terminal(key)
            if manager.sessions[key].exit_code is None:
                self._schedule_terminal_poll(manager, key)

    def shutdown(self) -> None:
        self._shutdown = True
        if self.stop_event is not None:
            self.stop_event.set()
        with self._stream_lock:
            self._stream_active = False
            if self._stream_timer is not None:
                self._stream_timer.cancel()
                self._stream_timer = None
        with self._terminal_lock:
            timers = list(self._terminal_polls.values())
            self._terminal_polls.clear()
        for timer in timers:
            timer.cancel()
        for manager in self._workspace_terminals.values():
            manager.stop_all()
