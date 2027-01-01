"""Opt-in Gemini integration check. Sends only a synthetic two-file project."""
import json
import os
from pathlib import Path
import sys
import tempfile


def main():
    from google import genai
    from google.genai import types

    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        profile = Path(os.environ["APPDATA"]) / "GD Assistant" / "api.json"
        if profile.exists():
            key = json.loads(profile.read_text(encoding="utf-8")).get("gemini_api_key", "")
    if not key:
        raise SystemExit("No Gemini API key configured")

    with tempfile.TemporaryDirectory(prefix="gd_live_") as tmp:
        os.environ["APPDATA"] = os.environ["USERPROFILE"] = os.environ["HOME"] = tmp
        from gd_core.code_agent import CodeAgentSession
        from gd_core.coding_tools import configure_code_mode, get_registry
        from gd_core.tool_registry import ToolRegistry

        root = Path(tmp) / "sample"
        root.mkdir()
        (root / "main.py").write_text("from prices import total\nprint(total(2))\n", encoding="utf-8")
        (root / "prices.py").write_text("def total(n):\n    return n * 3\n", encoding="utf-8")
        ctx = configure_code_mode(str(root), {"permission_mode": "supervised"})
        registry = ToolRegistry()
        for name in ("list_files", "read_file", "relevant_files"):
            registry.register(get_registry().get(name))

        options = types.HttpOptions(
            base_url="https://generativelanguage.googleapis.com", timeout=25000,
            retry_options=types.HttpRetryOptions(attempts=1),
        )
        with genai.Client(api_key=key, vertexai=False, http_options=options) as client:
            session = CodeAgentSession(client, context=ctx, registry=registry)
            session.system_instruction = session.system_instruction.replace(str(root.resolve()), "sample")
            answer = session.execute_turn(
                "First call list_files alone. After its response, use read_file on main.py. "
                "Then read the imported module in a separate call. Explain which function "
                "is called and state the printed number.", read_only=True, max_rounds=6,
            )
        rounds = [[c["name"] for c in m["tool_calls"]] for m in session.history if m.get("tool_calls")]
        results = [json.loads(m["content"])["status"] for m in session.history if m["role"] == "tool"]
        saved = session.checkpoints.load(session.task_id)
        print(session.model, rounds, results, saved["status"])
        print("Signed parts", sum(bool(p.get("thought_signature")) for m in saved["history"]
                                  for p in m.get("provider_content", {}).get("gemini", [])))
        if saved["status"] != "completed":
            # Do not log raw SDK exceptions, prompts, signatures or credentials.
            raise SystemExit("Missing thought_signature" if "thought_signature" in answer else "Live turn incomplete")
        assert len(rounds) >= 2 and all(status == "SUCCESS" for status in results)
        assert sum(row.count("read_file") for row in rounds) >= 2
        assert "total" in answer and "6" in answer
        print("Live Gemini analysis passed")


if __name__ == "__main__":
    if sys.argv[1:] != ["--live"]:
        raise SystemExit("Use --live to send the fixture to Gemini using the configured API key.")
    main()
