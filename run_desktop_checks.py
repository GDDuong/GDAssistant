"""Run Windows desktop checks in separate processes without provider credentials."""
import os
from pathlib import Path
import subprocess
import sys


def main():
    env = dict(os.environ, HF_HUB_OFFLINE="1", PYTHONUTF8="1")
    for key in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        env.pop(key, None)
    for name in ("config_smoke", "chat_meters", "chat_reliability", "chat_tools",
                 "skills", "qt_chat_ui", "qt_smoke"):
        script = f"test_{name}.py"
        print(f"Running {script}", flush=True)
        # Match the frozen app even when the developer has Tcl/Tk installed.
        subprocess.run([sys.executable, "-B", "-c",
                        "import runpy,sys; sys.modules['tkinter']=sys.modules['_tkinter']=None; "
                        "runpy.run_path(sys.argv.pop(), run_name='__main__')", script],
                       check=True, cwd=Path(__file__).parent, env=env)


if __name__ == "__main__":
    main()
