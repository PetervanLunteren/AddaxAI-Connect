"""
Translations for the text the server writes: emails and Telegram messages.

The one place that knows which languages exist and how a text is looked up.
The API and every worker use it. See "Translations" in DEVELOPERS.md.

English is written in the code, `_("Site")`, and is what a reader gets when a
language has no translation for a text, when the translation is marked fuzzy
(the English changed since it was made), or when the language is not known.
A missing translation is never an error.

Dates and numbers for people go through the format functions below. Babel
writes them, the same way for every language. A clock time is `%H:%M`
everywhere.

The translations are the `.po` files in `locales/`. They are read with Babel
when a language is first asked for and kept in memory, so there are no
compiled `.mo` files in git or in the images.

Server error messages and log lines are not translated.
"""
import io
from datetime import date
from functools import lru_cache
from gettext import NullTranslations
from pathlib import Path

from babel import Locale, UnknownLocaleError
from babel.dates import format_interval, format_skeleton
from babel.messages.mofile import write_mo
from babel.messages.pofile import read_po
from babel.numbers import format_decimal
from babel.support import Translations

# The languages a user can pick, as BCP 47 tags. A new language is a line
# here, a line in services/frontend/src/languages.ts and a folder in locales/.
ENGLISH = "en"
LANGUAGES = (ENGLISH, "nl", "es", "fr", "de", "ja", "zh-Hans", "pt-BR")

LOCALES_DIR = Path(__file__).parent / "locales"


def _babel_name(language: str) -> str:
    """Babel writes a tag with an underscore, "zh_Hans" for "zh-Hans"."""
    return language.replace("-", "_")


@lru_cache(maxsize=None)
def translations(language: str) -> NullTranslations:
    """The translations of one language. Use its `gettext` and `ngettext`.

    English, an unknown language and a language without a file all give the
    English text from the code.
    """
    po_file = LOCALES_DIR / _babel_name(language) / "LC_MESSAGES" / "messages.po"
    if language == ENGLISH or not po_file.is_file():
        return NullTranslations()
    with po_file.open(encoding="utf-8") as handle:
        catalog = read_po(handle)
    # Babel only reads the compiled form, so compile it in memory. Fuzzy
    # texts are left out by write_mo, which is what makes them show English.
    compiled = io.BytesIO()
    write_mo(compiled, catalog)
    compiled.seek(0)
    return Translations(compiled)


def N_(text: str) -> str:
    """Mark a text in a constant for translation, and return it as it is.

    A constant is built before any language is known. This lets the tool that
    collects the texts find it. Translate it where it is used, `_(LABELS[key])`.
    """
    return text


def _locale(language: str) -> Locale:
    """What Babel knows of a language. English for one it does not know."""
    try:
        return Locale.parse(_babel_name(language))
    except (UnknownLocaleError, ValueError):
        return Locale.parse(ENGLISH)


def format_date(value: date, language: str) -> str:
    """A day: "Wed, Aug 5, 2026" in English, "wo 5 aug 2026" in Dutch."""
    return format_skeleton("yMMMEd", value, locale=_locale(language))


def format_month(value: date, language: str) -> str:
    """The month of a day: "August 2026", "augustus 2026"."""
    return format_skeleton("yMMMM", value, locale=_locale(language))


def format_period(start: date, end: date, language: str) -> str:
    """A number of days: "Aug 3 – 9, 2026", "3–9 aug 2026"."""
    return format_interval(start, end, "yMMMd", locale=_locale(language))


def format_number(value: float, language: str) -> str:
    """A number: "1,234.5" in English, "1.234,5" in Dutch."""
    return format_decimal(value, locale=_locale(language))
