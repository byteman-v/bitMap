# Translations

Two kinds of files live here.

## `ui/<language>/*.json` — the app's own interface strings

Written for this project. The English text in the source code is the key; a missing entry simply stays English.
To add a language or fix a string, edit these files — pull requests are welcome.

## In-game names are not stored here

Names and descriptions of items, cargo, resources, creatures and skills in languages other than English come from
the game's own translation files. **They belong to Clockwork Labs, Inc. and are not part of this repository.**
The program downloads the file of the selected language from the public Clockwork Labs repository
([clockworklabs/BitCraftPublic](https://github.com/clockworklabs/BitCraftPublic), `I18N/<language>.csv`) to the
user's computer: `data/reference/i18n/<language>.csv`. The "Update names" button in the menu checks for a newer
version. Without the file every name simply stays English.

You can also put your own `<language>.csv` (columns `source,translation`) into `data/reference/i18n/`; the program
will not replace it without asking.

This is an unofficial, free, non-commercial fan project; it is not affiliated with or endorsed by Clockwork Labs.
