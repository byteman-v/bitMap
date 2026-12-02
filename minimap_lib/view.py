# Map view (zoom and center): parsing it from the map URL, defaults, and converting a game position.
# The bitjita map is one coordinate space for the whole world; the region in the URL only filters resource
# points, so the view can be centered on a player in any region.
import re

DEFAULT_ZOOM = 4.0
# Default center (N, E) is the middle of the world: the map world is 400 * 32 * 3 game units per axis and
# one cell of the URL coordinates is 3 units, i.e. 12,800 cells, middle 6400.
DEFAULT_CENTER = (6400, 6400)

_VIEW = re.compile(r"^#?(-?\d+(?:\.\d+)?)/(-?\d+(?:\.\d+)?)/(-?\d+(?:\.\d+)?)(?:&|$)")


def parse_view(hash_):
    m = _VIEW.match(hash_ or "")
    if not m:
        return None
    return float(m.group(1)), round(float(m.group(2))), round(float(m.group(3)))


def position_to_view(x, z):
    return round(z / 3), round(x / 3)
