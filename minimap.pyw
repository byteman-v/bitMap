# Entry point of the minimap without a console window: pythonw -I minimap.pyw.
# With -I the script folder is not on sys.path, so it is added here. Under pythonw errors are invisible,
# so any startup error is written to the log file in the data folder.
import os
import sys
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))


def fallback_log_path(app=None):
    app = Path(app or HERE)
    try:
        from minimap_lib import settings as cfg

        return cfg.settings_path(cfg.data_root(app)).with_suffix(".log")
    except Exception:
        import platform
        import re

        node = re.sub(r"[^A-Za-z0-9_-]", "_", platform.node() or "local")
        return app / "data" / f"minimap_{node}.log"


def fallback_log(text, path=None):
    try:
        path = Path(path or fallback_log_path())
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text.rstrip() + "\n")
    except Exception:
        pass


def run(log_path=None):
    try:
        import minimap
    except Exception:
        fallback_log("start (import minimap):\n" + traceback.format_exc(), log_path)
        return 1
    try:
        minimap.main()
    except Exception:
        minimap.log_exc("start (main)")
        return 1
    return 0


# Hard exit (os._exit) after main(): settings are already saved by then, and pywebview's reply threads
# (evaluate_js waits without a timeout) could otherwise keep an invisible pythonw process alive after the
# window is closed.
def entry(run_fn=run, exit_fn=None):
    code = run_fn()
    (exit_fn or os._exit)(code)


if __name__ == "__main__":
    entry()
