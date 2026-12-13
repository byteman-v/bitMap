# bitMap

**BitCraft minimap** — a small always-on-top map window and a crafting calculator for **BitCraft Online**. It sits over the game, follows
your character on a community map, finds resources and creatures, shows market prices and counts what a craft
really costs.

Windows only. Unofficial fan tool — see [Disclaimer](#disclaimer).

![Minimap: resource nodes around the character](docs/minimap.png)

<p>
  <img src="docs/calc-select.png" alt="Calculator: recipe tree" width="270">
  <img src="docs/calc-gather.png" alt="Calculator: what to gather" width="270">
  <img src="docs/calc-info.png" alt="Info: recipes as a tree of icons, prices" width="270">
</p>

## What it does

**Minimap**

- Shows the [bitjita.com](https://bitjita.com) or [bitcraftmap.com](https://bitcraftmap.com) map in a compact
  window that stays on top of the game; opacity and size are adjustable.
- Follows your character by nickname and draws the trail of where you have been; when the character moves to
  another region, the resource nodes switch to it.
- Search for resources and creatures by name, by tier, or by what they drop (type an item — get the nodes that
  give it). Tick several at once; a resource with no nodes in your region is marked, and "Search everywhere"
  shows it in all regions.
- Experience line: skill, gain, rate per hour and time to the next level while you work.
- Home point, "my markets", empire territories on or off, hide when the game is not the active window,
  `Ctrl+Shift+M` to hide and bring back. Settings in ⚙ are grouped, each with a short hint.

**Crafting calculator**

- Pick an item and a quantity — get the whole tree down to raw materials.
- Three views: choose recipes, what to gather, what to craft (grouped by station and skill).
- Knows your skill levels and tools and marks what you cannot make or gather yet.
- Accounts for random output and by-products; keeps your check marks and up to five saved calculations.
- A storage icon next to every item shows how much of it you already have in your region: backpack, settlement
  stash, bank, transport and house.
- "Info" tab in the same window: item search with a tier filter and an item card — recipes as a tree of item
  icons (how to get the item on the left, what it is used for on the right), sell and buy prices in your markets,
  7-day volume. The ℹ️ button on the map opens it, on the item from a link you have just copied in the game.
- "Notes" tab: one sheet of plain text that saves by itself.

**Languages**

- Game names (items, skills, resources): English, German, Spanish, French, Japanese, Russian,
  Polish, Brazilian Portuguese, Chinese (Simplified and Traditional).
- Switch in ⚙ → Language; names for the chosen language are downloaded on the first switch, "Update names"
  refreshes them.

## Install

1. Install [Python 3.11](https://www.python.org/downloads/windows/) (tick "Add python.exe to PATH"). The program
   is tested on 3.11; newer versions should work but are not checked.
2. Make sure the [Microsoft Edge WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/) is
   installed. Windows 11 and up-to-date Windows 10 already have it.
3. Download this repository (Code → Download ZIP) and unpack it anywhere, or `git clone` it.
4. In the unpacked folder run:

   ```
   pip install -r requirements.txt
   ```

5. Start `minimap.pyw` with a double click (or `pythonw minimap.pyw`).

On the first start the program asks to download the game reference (recipes, items, resources — about 15 MB) from
[BitCraftToolBox/BitCraft_GameData](https://github.com/BitCraftToolBox/BitCraft_GameData). After that it checks for
a newer reference once a day.

Then open ⚙, type your nickname and pick your region. The calculator opens with the 🧮 button.

To update, unpack the new version into a fresh folder and move your `data` folder into it. Settings, notes, logs,
downloaded icons and the game reference live only in `data` next to the program; nothing is written anywhere else. To uninstall, delete the
folder.

## If something does not work

- The log is `data/minimap_<computer name>.log` (the calculator writes `data/minimap_calc_<computer name>.log`).
  The first line of every start shows the program version.
- "The Edge WebView2 engine did not start" — install the WebView2 Runtime (step 2 above) and start again.
- The map stays empty or the character is not followed — the map sites or the relay may be down; try the other
  map in ⚙ → Map → Map site and check again later.
- To start from scratch, close the program and delete the `data` folder.

When you open an issue, attach the last lines of the log and say which version you run.

## What it talks to

The program has no account, no login and no token. It only reads public data:

| Service | What for |
| --- | --- |
| bitjita.com | map, player lookup by nickname, prices and market orders, skill levels and toolbelt; fallback for storages and item icons |
| bitcraftmap.com | alternative map |
| relay.bitcraftsync.app | live position and experience of the character you named, and that character's storages |
| github.com (BitCraft_GameData) | game reference tables |
| github.com (clockworklabs/BitCraftPublic) | in-game names for the chosen language, item and gathering place icons |

What leaves your computer:

- the nickname you type — to bitjita.com, to find the player;
- the numeric id of that player — to bitjita.com, to relay.bitcraftsync.app and, as part of the map address, to
  bitcraftmap.com;
- item ids — to bitjita.com, when you open prices;
- icon file names from the game reference — to github.com (and to bitjita.com as a fallback), when an icon is shown
  for the first time.

Nothing else is sent, and nothing is sent to the author of this program.

## How it works with the map sites

The map you see is the real page of bitjita.com or bitcraftmap.com opened in an embedded browser (WebView2). To
make it a minimap, the program adds its own script and styles to that page: it draws the header, the search and
the trail, hides the site's own panels that do not fit a small window, and reads the map camera to follow the
character. It does not change anything on the sites themselves.

The page in that window can call a small set of program functions (save a setting, open the calculator or the item
info). The program accepts these calls only from the two map sites, checks every argument, and refuses to start
if that protection cannot be installed. A page cannot run commands or read files on your computer through it.

The ℹ️ button reads the clipboard once, when you press it, and only looks for a game item link there (the text the
game copies when you link an item in chat). Nothing else from the clipboard is used or sent.

If a map site changes its layout, parts of the minimap may stop working until the program is updated; the log
will say what was not found.

**The program does not automate the game.** It never sends input to the game window and does not read the game's
memory or files. The only thing it takes from the game is where its window is on the screen, to stay attached to
it. It is a map and a calculator.

## Disclaimer

This is an unofficial fan project. It is not affiliated with, endorsed by or supported by Clockwork Labs.
BitCraft and BitCraft Online are trademarks of Clockwork Labs.

In-game names in languages other than English are not part of this repository. When you pick a language, the
program downloads the game's translation file for it from the public Clockwork Labs repository
([clockworklabs/BitCraftPublic](https://github.com/clockworklabs/BitCraftPublic)) to your own computer
(`data/reference/i18n/<language>.csv`); the "Update names" button next to the language list checks for a newer
version. Based on BitCraft assets by Clockwork Labs; these texts belong to Clockwork Labs.

Item and gathering place icons are not part of this repository either. The program downloads each icon from the
same public Clockwork Labs repository the first time it is shown and keeps it on your computer (`data/icons/`).
Based on BitCraft assets by Clockwork Labs; the icons belong to Clockwork Labs.

The maps belong to their authors (bitjita.com, bitcraftmap.com); the program shows them in a window and does not
copy their data. The bundled font is JetBrains Mono (SIL Open Font License, see `ui/theme/fonts/OFL.txt`).

## License

MIT, © 2026 byteman — see [LICENSE](LICENSE). The license does not cover game texts and icons downloaded from Clockwork Labs.
