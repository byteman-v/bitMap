# CSS selectors for the markup of the two map sites, all in one place. Everything takes them from here:
# overlay.css ({{name}} tokens are substituted), the page scripts (window.__MM_SEL) and the "canary" check
# that logs which selector has disappeared. The selectors were taken from the sites' live markup and are
# not a stable interface: if a site changes its markup, only this file needs fixing.
import re

MAP = 'div:has(> [aria-label^="Map of the BitCraft world"])'
LAYERS_BUTTON = 'button[aria-label="Layers and live data"]'

SEL = {
    "map": MAP,
    "zoomIn": MAP + ' button[aria-label="Zoom in"]',
    "zoomOut": MAP + ' button[aria-label="Zoom out"]',
    "layers": MAP + " " + LAYERS_BUTTON,
    "searchMap": MAP + ' button[aria-label="Search the map"]',
    "coords": MAP + ' div:has(> button[aria-label="Keyboard shortcuts"])',
    "clock": MAP + " > div.absolute.bottom-3.left-3",
    "controls": MAP + " > div.absolute.z-20",
    "topLeft": MAP + " > div.absolute.top-3.left-3",
    "bottomRight": MAP + " > div.absolute.right-3.bottom-3",
    "layersGroup": MAP + " div:has(> " + LAYERS_BUTTON + ")",
    "status": MAP + ' [role="status"]',
    "pill": MAP + " > div.absolute.top-3.left-3 div:has(> div.flex-col)",
    # inside the pill: the loading icon and the block with "<name> — N nodes" and the status line (overlay.js reads them)
    "pillSpin": ".animate-spin",
    "pillBody": "div.flex-col",
    "placeCard": MAP + ' [role="dialog"][aria-label="Selected place"]',
    "placeClose": MAP + ' [role="dialog"][aria-label="Selected place"] > :first-child > button',
    "tip": MAP + ' div:has(> button:is([aria-label="Dismiss tip"], [title="Dismiss tip"]))',
    "layersButton": LAYERS_BUTTON,
    "closePanel": 'button[aria-label="Close the layers panel"]',
    "layersPanel": '[aria-label="Layers and live data"]:not(button)',
    "bjFollowSwitch": '[role="switch"][aria-label^="Keep the camera on"]',
    "bcmRoot": "div.h-viewport.w-screen",
    "bcmMap": "div.h-viewport.w-screen > div.z-map",
    "bcmSearch": "div.z-search",
    "bcmCorner": "div.h-viewport.w-screen > div.z-ui.left-3",
    "bcmClosePanel": 'button[aria-label="Close panel"]',
    "bcmTabs": "div.fixed.bottom-0.h-12",
    "bcmSheet": "div.fixed.bottom-12",
    "bcmTileLoaded": ".leaflet-tile-loaded",
    "bcmPlayerClass": "player-marker-icon",
    "bcmPopup": ".leaflet-popup",
    "bcmFollowBtn": '[data-action="follow-player"]',
    "bcmDetail": "div.fixed.z-overlay.rounded-t-xl",
    "bcmDetailBackdrop": 'button[aria-label="Collapse detail"]',
    "bcmDetailDismiss": 'button[aria-label="Dismiss"]',
    "bcmTabTracking": 'button[aria-label="Tracking"]',
    "bcmRemoveTrack": 'button[aria-label="Remove tracking"]',
    "bcmSearchInput": 'div.z-search input[type="text"]',
    "bcmSheetBackdrop": 'button.fixed.inset-0[aria-label="Close panel"]',
}

# What the canary checks: always present on bitjita / only while something is selected / always present
# on bitcraftmap. The remaining selectors exist on the page only in certain states (an open panel, a
# clicked point) and are not checked.
CANARY_ALWAYS = (
    "map",
    "zoomIn",
    "zoomOut",
    "layers",
    "searchMap",
    "coords",
    "clock",
    "controls",
    "topLeft",
    "bottomRight",
    "layersGroup",
    "status",
)
CANARY_SELECTED = ("pill",)
CANARY_BCM = ("bcmRoot", "bcmMap", "bcmSearch", "bcmCorner", "bcmTabs", "bcmTabTracking", "bcmSearchInput")

TOKEN = re.compile(r"\{\{(\w+)\}\}")


def render_css(css):
    return TOKEN.sub(lambda m: SEL[m.group(1)], css)


def for_page():
    return {
        **SEL,
        "canary": {"always": list(CANARY_ALWAYS), "selected": list(CANARY_SELECTED), "bcm": list(CANARY_BCM)},
    }
