"""Start the app once, close it again and report how far it got.

Runs a temporary copy of app/ with a temporary home folder, EDDN sending off and
Python network connections blocked, so no real settings, data or journals are used.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1] / "app"
RUN_SECONDS = 10
TIMEOUT_SECONDS = 120

# Player data and secrets that must never reach the copy.
EXCLUDED = shutil.ignore_patterns(
    ".venv", "dist", "build", "__pycache__", "*.log", "config.json", "config.json.backup*",
    "user_data.db*", "user_hotspots.db*", "marketplace_cache.db*", "edsm_powerplay.db*",
    "discord_secrets.py", "Reports", "Ship Presets", "BookmarkScreenshots",
)


def run_child(main_py: str) -> None:
    import runpy
    import socket
    import tkinter
    import tkinter.messagebox

    def refuse(*args, **kwargs):
        raise OSError("network blocked by smoke test")

    socket.socket.connect = socket.socket.connect_ex = refuse
    socket.getaddrinfo = socket.create_connection = refuse
    try:
        import zmq  # connects natively, so the socket patches do not reach it
        zmq.Socket.connect = lambda self, address: None
    except ImportError:
        pass

    def message(title=None, text=None, *args, **kwargs):
        print(f"SMOKE: message box: {title}: {text}", flush=True)
        return False

    for name in ("showinfo", "showwarning", "showerror", "askyesno",
                 "askokcancel", "askyesnocancel", "askretrycancel", "askquestion"):
        setattr(tkinter.messagebox, name, message)

    errors = []
    original_report = tkinter.Tk.report_callback_exception

    def report(self, exc, value, trace):
        errors.append(value)
        original_report(self, exc, value, trace)

    tkinter.Tk.report_callback_exception = report
    original_mainloop = tkinter.Misc.mainloop

    def mainloop(self, n=0):
        def close():
            print("SMOKE: closing", flush=True)
            if errors:
                print(f"SMOKE: {len(errors)} error(s) in Tk callbacks", flush=True)
            else:
                print("SMOKE: PASS", flush=True)
            self._on_close()

        print("SMOKE: main loop reached", flush=True)
        self.after(RUN_SECONDS * 1000, close)
        original_mainloop(self, n)

    tkinter.Tk.mainloop = mainloop
    sys.path.insert(0, os.path.dirname(main_py))
    sys.argv = [main_py]
    runpy.run_path(main_py, run_name="__main__")


def main() -> int:
    sys.stdout.reconfigure(errors="replace")
    with tempfile.TemporaryDirectory(prefix="elitemining_smoke_", ignore_cleanup_errors=True) as temp:
        root = Path(temp)
        app = root / "EliteMining" / "app"
        shutil.copytree(APP_DIR, app, ignore=EXCLUDED)
        home, journals = root / "home", root / "journals"
        for folder in (home, journals, home / "temp"):
            folder.mkdir()

        config = json.loads((app / "config.json.template").read_text(encoding="utf-8-sig"))
        config.update(eddn_send_enabled=False, journal_dir=str(journals))
        (app / "config.json").write_text(json.dumps(config), encoding="utf-8")

        env = dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
        for name in ("HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA",
                     "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME"):
            env[name] = str(home)
        env["TEMP"] = env["TMP"] = str(home / "temp")

        output = root / "output.txt"
        with open(output, "w", encoding="utf-8") as log:
            try:
                code = subprocess.run(
                    [sys.executable, str(Path(__file__).resolve()), "--child", str(app / "main.py")],
                    cwd=app, env=env, stdout=log, stderr=subprocess.STDOUT,
                    timeout=TIMEOUT_SECONDS).returncode
            except subprocess.TimeoutExpired:
                code = "timeout"
        text = output.read_text(encoding="utf-8", errors="replace")

    passed = code == 0 and "SMOKE: PASS" in text
    if "--verbose" in sys.argv or not passed:
        print(text[-6000:])
    print("\n".join(line for line in text.splitlines() if line.startswith("SMOKE:")))
    print(f"Smoke test {'passed' if passed else 'FAILED'} (exit code {code})")
    return 0 if passed else 1


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--child":
        run_child(sys.argv[2])
    else:
        sys.exit(main())
