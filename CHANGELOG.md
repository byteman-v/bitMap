# Changelog

## 0.2.0 — 2026-12-11

- Item info moved into the calculator window: two tabs, "Calculator" and "Info". The ℹ️ button on the map opens
  the Info tab — on the item from a freshly copied link, otherwise on the last item you looked at or the item
  search. The tab, the last item and the search query are remembered when the window is closed.
- "Calculate" in an item card opens that item on the Calculator tab of the same window.
- Info tab: a "→" (forward) button next to "←"; prices for an item opened from the map are requested at once.
- The calculator opens faster: the minimap starts it hidden shortly after its own start, the ✕ button (and Alt+F4)
  hides the window instead of ending the process, and a request from the minimap is picked up within ~0.1 s.
  The calculator still closes together with the minimap.
- In-game names are no longer shipped with the program: the translation file is downloaded from the public
  Clockwork Labs repository when you pick a language; "Update names" in ⚙ checks for a newer version. New name languages:
  Polish, Brazilian Portuguese, Chinese (Simplified and Traditional).
- Map search: "Select all" ticks every row found (up to the limit of 20); the actions are one row under the
  list; the tier comes first in a row ("T2 | …"); the list is as wide as the window; a long row scrolls
  sideways under the mouse (and in the Info item search) instead of changing its height.
- Calculator: hovering a saved calculation shows its full name.
- bitjita: the "Selected place" card now fits the window and its close button is visible.

- Header buttons use line icons instead of emoji; thinner scrollbars everywhere in the window and in the calculator.
- Search: tick several resources and creatures at once (up to 20); ticked ones stay on top, "Clear all" and "Done"
  at the bottom; the typed query stays in the field and the badge shows how many are ticked.
- Item info (ℹ️): without a freshly copied item link it opens an item search with a tier filter; "←" goes back to
  the search, the magnifier in any card opens it.
- Both searches: arrow keys and Enter pressed right after typing act on the new results; arrow keys keep the
  highlighted row in view; ticking a row no longer scrolls a long list back to the top.

## 0.1.0 — 2026-12-02

First public version.

- Minimap window over the game: bitjita.com or bitcraftmap.com map, follows the character, draws the trail.
- Search for resources and creatures by name, tier or drop.
- Item card with recipes, uses and market prices.
- Experience line with rate per hour and time to the next level.
- Crafting calculator: recipe tree, gather and craft lists, skill and tool requirements, saved calculations.
- English and Russian interface; game names in English, German, Spanish, French, Japanese and Russian.
- The game reference is downloaded on the first start and refreshed once a day.
