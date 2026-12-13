"""
Translations for the text the server writes: emails and Telegram messages.

The one place that knows which languages exist and how a text is looked up.
The API and every worker use it. See "Translations" in DEVELOPERS.md.

English is written in the code, `_("Site")`, and is what a reader gets when a
language has no translation for a text, when the translation is marked fuzzy
(the English changed since it was made), or when the language is not known.
A missing translation is never an error.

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
from babel.dates import format_date as babel_format_date
from babel.messages.mofile import write_mo
from babel.messages.pofile import read_po
from babel.support import Translations

# The languages a user can pick, as BCP 47 tags. A new language is a line
# here, a line in services/frontend/src/i18n.ts and a folder in locales/.
ENGLISH = "en"
LANGUAGES = (ENGLISH, "nl")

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


def format_date(value: date, language: str) -> str:
    """A date for people, with the weekday: "Sat, 12 Dec 2026" in English,
    "za 12 dec 2026" in Dutch. English for a language Babel does not know."""
    try:
        locale = Locale.parse(_babel_name(language))
    except (UnknownLocaleError, ValueError):
        locale = Locale.parse(ENGLISH)
    # English keeps the form the emails always had. The other languages get
    # the same parts in their own order.
    if locale.language == ENGLISH:
        return babel_format_date(value, "EEE, dd MMM y", locale=locale)
    return babel_format_date(value, locale.datetime_skeletons["yMMMEd"], locale=locale)
