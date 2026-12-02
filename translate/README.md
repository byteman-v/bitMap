# Translations

Two kinds of files live here.

## `ui/<language>/*.json` — the app's own interface strings

Written for this project. The English text in the source code is the key; a missing entry simply stays English.
To add a language or fix a string, edit these files — pull requests are welcome.

## `names/<language>.csv` — in-game names and descriptions

Names and descriptions of items, cargo, resources, creatures, skills and buildings as they appear in
**BitCraft Online**, in the languages the game ships with (`source` is the English name, `translation` is the
localized one). They are here only so that the map and the calculator can show an item under the same name the
player sees in the game.

**These texts belong to Clockwork Labs, Inc.** This is an unofficial, free, non-commercial fan project; it is not
affiliated with or endorsed by Clockwork Labs. The files contain no dialogue, quests or other game text beyond the
names and descriptions the app displays.

**If you represent Clockwork Labs and want these files removed, open an issue or contact the repository owner —
they will be removed at the first request.** The app keeps working without them: every name falls back to English.

You can also use your own file: put a full `<language>.csv` (columns `source,translation`) into
`data/reference/i18n/` and the app will read it instead of the one shipped here.
