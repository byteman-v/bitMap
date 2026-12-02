# Entry point of the crafting calculator without a console window: pythonw -I calc.pyw.
# With -I the script folder is not on sys.path, so it is added here. Under pythonw errors are invisible,
# so any startup error is written to the calculator's log file in the data folder.
import time

# Start of the startup timing (calc.StartMarks) - taken before the other imports on purpose.
STARTED = time.perf_counter()

import os
import sys
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))


def fallback_log_path(app=None):
    app = Path(app or HERE)
    try:
        from minimap_lib import settings as cfg

        return cfg.sibling_path(cfg.settings_path(cfg.data_root(app)), "calc", ".log")
    except Exception:
        import platform
        import re

        node = re.sub(r"[^A-Za-z0-9_-]", "_", platform.node() or "local")
        return app / "data" / f"minimap_calc_{node}.log"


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
        import calc
    except Exception:
        fallback_log("start (import calc):\n" + traceback.format_exc(), log_path)
        return 1
    try:
        calc.main()
    except Exception:
        calc.log_exc("start (main)")
        return 1
    return 0


# Hard exit (os._exit) after main(), as in minimap.pyw: calculations are already saved, and pywebview's
# reply threads could otherwise keep an invisible pythonw process alive.
def entry(run_fn=run, exit_fn=None):
    code = run_fn()
    (exit_fn or os._exit)(code)


if __name__ == "__main__":
    entry()
