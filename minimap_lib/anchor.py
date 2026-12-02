# Keeps the minimap at a fixed offset from the top-left corner of the game window (physical pixels).
# Moving the minimap inside the game window records the offset; moving it outside (another monitor)
# removes the anchor. When the game window appears or moves, the minimap is put back at its offset,
# kept inside the game window. Only the game window's rectangle and process name are read.

GAME_TITLE = "BitCraft"
GAME_EXE = "bitcraft.exe"
# Windows reports the corner of a minimized window as (-32000, -32000) (observed). A minimized game is
# treated as "no game"; without this the minimap followed it off screen.
MINIMIZED_XY = -32000


def inside(px, py, rect):
    x, y, w, h = rect
    return x <= px < x + w and y <= py < y + h


def place(game, own, dx, dy):
    gx, gy, gw, gh = game
    _, _, w, h = own
    x = min(gx + dx, gx + max(0, gw - w))
    y = min(gy + dy, gy + max(0, gh - h))
    return max(gx, x), max(gy, y)


class GameAnchor:
    def __init__(self, settings, win, own, save_later):
        self.s, self._win, self._own, self._save_later = settings, win, own, save_later
        self._game = 0
        self._last = None
        self._placed = None

    # Rectangle of the game window or None. The window is found by title and accepted only if its process
    # is the game executable; the handle is cached while it stays valid.
    def game_rect(self):
        g = self._game
        if not (g and self._win.is_window(g)):
            g = self._win.find_window(GAME_TITLE)
            g = g if g and (self._win.process_name(g) or "").lower() == GAME_EXE else 0
            self._game = g
        rect = self._win.window_rect(g) if g else None
        if rect and rect[0] <= MINIMIZED_XY and rect[1] <= MINIMIZED_XY:
            return None
        return rect

    def tick(self):
        own = self._own()
        game = self.game_rect() if own else None
        if not game:
            self._last = None
            return
        if game == self._last:
            return
        self._last = game
        if not self.s.game_anchor:
            self.moved()
            return
        rect = self._win.window_rect(own)
        if not rect:
            return
        x, y = place(game, rect, self.s.game_dx, self.s.game_dy)
        if (x, y) != (rect[0], rect[1]):
            self._placed = (x, y)
            self._win.move(own, x, y)

    # Window-moved event. A move to the spot where tick() itself just put the window (_placed) is an echo
    # of our own move, not the user's choice, and does not rewrite the offset.
    def moved(self):
        own = self._own()
        game = self.game_rect() if own else None
        rect = self._win.window_rect(own) if game else None
        if not rect:
            return
        if (rect[0], rect[1]) == self._placed:
            return
        self._placed = None
        if inside(rect[0], rect[1], game):
            dx, dy = rect[0] - game[0], rect[1] - game[1]
            if (self.s.game_anchor, self.s.game_dx, self.s.game_dy) != (True, dx, dy):
                self.s.game_anchor, self.s.game_dx, self.s.game_dy = True, dx, dy
                self._save_later()
        elif self.s.game_anchor:
            self.s.game_anchor = False
            self._save_later()
