# Changelog

## 0.3.0 — 2026-12-13

- Calculator window: a third tab, "Notes" — one sheet of plain text that saves by itself.
- Info tab: recipes are shown as a tree of item icons. The item is in the middle, ways to get it are on the left,
  recipes that use it are on the right. A click on a tile opens that item; the arrow next to a tile unfolds the
  next level. The tree can be dragged with the mouse.
- Info tab: gathering places show their picture.
- Calculator: a storage icon next to every item shows how much of it you already have in your region — backpack,
  settlement stash, bank, transport and house. Green — enough, yellow — at least half, white — less, grey — none.
- ⚙ menu: settings are split into four foldable groups — Player, Map, Window, Calculator — with a short hint
  under every setting.
- ⚙ menu, new settings: "My region" (whose storages are counted), "Show empire territories", the order of the
  recipe tree and "Mine first (by skill level)".
- Map search: a ticked resource with no nodes in the current region turns red; "Search everywhere" shows its nodes
  in all regions.
- Follow mode: when the character moves to another region, resource nodes switch to that region.
- XP line: the rate follows the current pace sooner; the time to the next level shows seconds when it is close.
- Calculator: the window header follows the open tab; the item card no longer shows "volume".
- Fixes: map layers are no longer reset when you pick a resource or a region; icons that failed to download are
  asked again later; prices no longer hang on "loading".

Going back to 0.2.0 deletes the notes.

## 0.2.0 — 2026-12-11

- Item info moved into the calculator window: two tabs, "Calculator" and "Info". The ℹ️ button on the map opens
  the Info tab; without a copied item link it opens an item search with a tier filter.
- Info tab: "←" and "→" buttons; "Calculate" in an item card opens that item on the Calculator tab.
- The calculator opens faster: ✕ hides the window instead of closing it.
- Map search: tick several resources and creatures at once (up to 20), "Select all", "Clear all".
- In-game names are downloaded when you pick a language; "Update names" in ⚙ checks for a newer version.
  New name languages: Polish, Brazilian Portuguese, Chinese (Simplified and Traditional).
- Header buttons use line icons instead of emoji; thinner scrollbars; long rows scroll sideways under the mouse.
- Both searches: arrow keys and Enter work right after typing.

## 0.1.0 — 2026-12-02

First public version.

- Minimap window over the game: follows the character and draws the trail.
- Search for resources and creatures by name, tier or drop.
- Item card with recipes, uses and market prices.
- Experience line with rate per hour and time to the next level.
- Crafting calculator: recipe tree, gather and craft lists, skill and tool requirements, saved calculations.
- English and Russian interface; game names in English, German, Spanish, French, Japanese and Russian.
- The game reference is downloaded on the first start and refreshed once a day.
