# Builds the map URL shown in the window, for either site: bitjita.com/map or bitcraftmap.com.
import math
from urllib.parse import quote

# Game regions: region number -> name, as listed by the bitjita API (/api/regions).
REGIONS = {
    7: "Talora",
    8: "Ossura",
    9: "Serek",
    12: "Dalen",
    13: "Hexalis",
    14: "Evara",
    17: "Morven",
    18: "Keldan",
    19: "Veska",
}

BASE = "https://bitjita.com/map"
BCM_BASE = "https://bitcraftmap.com/"

SITES = ("bitjita", "bitcraftmap")
DEFAULT_SITE = "bitjita"

# The two sites count zoom differently. bitcraftmap draws 2^z pixels per game unit, bitjita 0.03 * 2^z
# (both read from the sites' map code). The saved view uses bitjita's zoom, so the same scale on
# bitcraftmap is z + log2(0.03), clamped to that site's zoom range of -5..5.
BCM_ZOOM_SHIFT = math.log2(0.03)
BCM_ZOOM_MIN, BCM_ZOOM_MAX = -5.0, 5.0


def bcm_zoom(z):
    return round(min(BCM_ZOOM_MAX, max(BCM_ZOOM_MIN, z + BCM_ZOOM_SHIFT)), 1)


# bitcraftmap.com URL. Query parameters as the site reads them on page load: center=N,E and zoom - the
# view; regionId; resourceId / enemyId - ids from the game reference (a resource group is a comma list);
# playerId - the player marker; followPlayer=1 - follow the player.
def bcm_url(kind, id, region, player_id, follow, view=None, mob=None, everywhere=False):
    parts = []
    if view:
        z, n, e = view
        parts += [f"center={n},{e}", f"zoom={bcm_zoom(z):.1f}"]
    if not everywhere:  # "Search everywhere": no regionId, the site then shows all regions
        parts.append(f"regionId={region}")
    if kind and id is not None:
        if isinstance(id, (tuple, list)):
            id = ",".join(str(int(x)) for x in id) or None
        if id is not None:
            parts.append(f"{'resourceId' if kind == 'res' else 'enemyId'}={id}")
    if mob:
        parts.append("enemyId=" + ",".join(str(int(x)) for x in mob))
    if player_id:
        parts.append(f"playerId={quote(str(player_id), safe='')}")
        if follow:
            parts.append("followPlayer=1")
    return BCM_BASE + "?" + "&".join(parts)


# bitjita map URL; everything goes after "#": view "zoom/N/E", res= or mob= (selection), r= (region),
# pid= and follow=1. The order is the one the map itself writes, so its own rewrite does not change the
# string. pid/follow are added only when following: with pid the map flies to the player on load and
# overrides the saved view. The map reads them only on load, so changing them needs a page reload.
def map_url(kind, id, region, player_id, follow, view=None, site=DEFAULT_SITE, mob=None, everywhere=False):
    if site == "bitcraftmap":
        return bcm_url(kind, id, region, player_id, follow, view, mob=mob, everywhere=everywhere)
    parts = []
    if view:
        z, n, e = view
        parts.append(f"{z:g}/{n}/{e}")
    if kind and id is not None and not (isinstance(id, (tuple, list)) and not id):
        value = ",".join(str(i) for i in id) if isinstance(id, (tuple, list)) else id
        parts.append(f"{kind}={value}")
    if mob:
        parts.append("mob=" + ",".join(str(int(x)) for x in mob))
    # "Search everywhere": every region of the world, ascending (the map reads r= as a comma list, map code 12.12)
    parts.append("r=" + (",".join(str(r) for r in sorted(REGIONS)) if everywhere else str(region)))
    if follow and player_id:
        parts += [f"pid={quote(str(player_id), safe='')}", "follow=1"]
    return BASE + "#" + "&".join(parts)
