# Program language: UI strings and in-game names.
# UI strings are written in English in the code; the English string is both the default text and the
# translation key: t("Save") returns the translation, or "Save" when there is none. Substitutions: {name}.
# When one English word needs two translations, the key carries a hint after "@@" ("Open@@verb"); the hint
# never reaches the English text. Plurals: tn(n, "kind|kinds") - the key is the English forms joined
# with "|", the translation is that language's forms joined with "|".
# Files: translate/ui/<lang>/*.json {English: translation}; translate/names/<lang>.csv - in-game names.
# Logs are always English and do not go through t().
# The language is set once at startup (set_lang), so do not call t() at import time: a module-level
# t("...") would be evaluated before the language is chosen and stay English.
import json
import re
from pathlib import Path

LANGS = {"en": "English", "ru": "Русский", "de": "Deutsch", "es": "Español", "fr": "Français", "jp": "日本語"}
DEFAULT = "en"
TRANSLATE = Path(__file__).resolve().parents[1] / "translate"
UI_DIR = TRANSLATE / "ui"
NAMES_DIR = TRANSLATE / "names"
MARK = "@@"

_lang = DEFAULT
_ui = {}
_FILL = re.compile(r"\{(\w+)\}")


def norm(lang):
    return lang if isinstance(lang, str) and lang in LANGS else DEFAULT


def ui_for(lang, ui_dir=None):
    out = {}
    folder = Path(ui_dir or UI_DIR) / norm(lang)
    try:
        files = sorted(folder.glob("*.json"))
    except OSError:
        return out
    for path in files:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(raw, dict):
            for k, v in raw.items():
                if isinstance(k, str) and isinstance(v, str) and v and k not in out:
                    out[k] = v
    return out


def set_lang(lang, ui_dir=None):
    global _lang, _ui
    _lang = norm(lang)
    _ui = {} if _lang == DEFAULT else ui_for(_lang, ui_dir)
    return _lang


def lang():
    return _lang


def _fill(text, kw):
    return _FILL.sub(lambda m: str(kw[m.group(1)]) if m.group(1) in kw else m.group(0), text) if kw else text


def t(text, **kw):
    return _fill(_ui.get(text) or text.split(MARK, 1)[0], kw)


def en(text, **kw):
    return _fill(text.split(MARK, 1)[0], kw)


def plural_index(n, lang_code=None):
    code = lang_code or _lang
    n = abs(int(n))
    if code == "ru":
        if n % 10 == 1 and n % 100 != 11:
            return 0
        return 1 if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else 2
    if code == "jp":
        return 0
    if code == "fr":
        return 0 if n <= 1 else 1
    return 0 if n == 1 else 1


# Picks the plural form for n. With no translation the English forms are used with the English rule
# (not the rule of the selected language). {n} is available in the text.
def tn(n, forms, **kw):
    found = _ui.get(forms)
    parts = (found or forms.split(MARK, 1)[0]).split("|")
    i = plural_index(n, _lang if found else DEFAULT)
    return _fill(parts[min(i, len(parts) - 1)], dict(kw, n=n))


def page_data():
    return {"lang": _lang, "ui": dict(_ui), "langs": [[code, name] for code, name in LANGS.items()]}


def page_js():
    return f"window.__MM_LANG = {json.dumps(page_data(), ensure_ascii=False)};\n"


# File with in-game names for a language; None for English (reference names are already English).
# Lookup order: a full translation file the user put into the reference (<reference>/i18n/<lang>.csv),
# then the bundled translate/names/<lang>.csv. If neither exists, the first path is returned anyway:
# the reader tells "no file" (English names) from "unreadable file" itself.
def names_path(ref_dir, lang_code=None):
    code = norm(lang_code or _lang)
    if code == DEFAULT:
        return None
    own = Path(ref_dir) / "i18n" / f"{code}.csv"
    if NAMES_DIR is not None and not own.exists():
        shipped = Path(NAMES_DIR) / f"{code}.csv"
        if shipped.is_file():
            return shipped
    return own
