# Two small pieces of main(): the gate that decides whether the player's position is polled, and the
# deferred settings saver.
import threading
import time


class TrailGate:
    def __init__(self, settings, hwnd, is_visible):
        self._s, self._hwnd, self._visible = settings, hwnd, is_visible

    def __call__(self):
        s, h = self._s, self._hwnd()
        if s.player_id and h and self._visible(h):
            return s.player_id
        return None


# Deferred save: later(delay) means "save within delay seconds". A later deadline never postpones an
# earlier one - the map view changes every second while following, and it must not keep pushing back the
# save of a window move. flush() saves now if something is pending; cancel() forgets it.
class SaveScheduler:
    def __init__(self, save, timer=threading.Timer, clock=time.monotonic):
        self._save, self._timer_cls, self._clock = save, timer, clock
        self._lock = threading.Lock()
        self._timer = None
        self._due = None

    @property
    def pending(self):
        with self._lock:
            return self._timer is not None

    def later(self, delay):
        with self._lock:
            due = self._clock() + delay
            if self._timer is not None and self._due <= due:
                return
            if self._timer is not None:
                self._timer.cancel()
            self._due = due
            self._timer = self._timer_cls(delay, self._fire)
            self._timer.daemon = True
            self._timer.start()

    def _fire(self):
        with self._lock:
            self._timer = self._due = None
        self._save()

    def flush(self):
        with self._lock:
            pending = self._timer is not None
            if pending:
                self._timer.cancel()
            self._timer = self._due = None
        if pending:
            self._save()

    def cancel(self):
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
            self._timer = self._due = None
