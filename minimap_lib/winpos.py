# Window place and size in logical pixels without drift.
# pywebview (winforms) places a window at int(logical * scale) physical pixels and reports
# int(physical / scale) in its moved/resized events. Both truncate, so at a display scale other than 100 %
# a saved position creeps up and left by a pixel on every run (observed). Here the logical value is chosen
# so that int(logical * scale) gives back the same physical place.
import math


def to_logical(phys, scale, prev):
    phys = int(phys)
    if scale <= 0:
        return phys
    if int(prev * scale) == phys:
        return int(prev)
    lo = math.floor(phys / scale)
    cands = (lo, lo + 1, lo - 1)
    return min(cands, key=lambda v: (abs(int(v * scale) - phys), abs(v - phys / scale)))
