# Watches the game reference folder: has it changed since the last check. Only file names, modification
# times and sizes are compared; contents are not read.
import time
from pathlib import Path

from minimap_lib import i18n


# changed() takes a fingerprint of the *.json tables and the names file at most once per interval and
# reports whether it differs from the previous one. The baseline is taken at construction, so an edit
# between construction and the first check is not missed. Files starting with "_" are service files that
# are rewritten daily and are ignored.
class RefStamp:
    def __init__(self, ref_dir, interval=60.0, clock=time.monotonic):
        self._ref = Path(ref_dir)
        self._interval = interval
        self._clock = clock
        self._last_check = clock()
        self._stamp = self._snapshot()

    def _snapshot(self):
        files = []
        try:
            files = [p for p in self._ref.glob("*.json") if not p.name.startswith("_")]
        except OSError:
            pass
        files.append(self._ref / "i18n" / f"{i18n.lang() if i18n.lang() != i18n.DEFAULT else 'ru'}.csv")
        out = []
        for p in files:
            try:
                st = p.stat()
            except OSError:
                continue
            out.append((p.name, st.st_mtime_ns, st.st_size))
        return tuple(sorted(out))

    # Something was written into the reference just now (names.py): the next changed() compares for real
    # instead of waiting out the interval.
    def expire(self):
        self._last_check = None

    def changed(self):
        now = self._clock()
        if self._last_check is not None and now - self._last_check < self._interval:
            return False
        self._last_check = now
        stamp = self._snapshot()
        diff = stamp != self._stamp
        self._stamp = stamp
        return diff
