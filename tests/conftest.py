"""
Root conftest for AddaxAI-Connect tests.

Sets environment variables BEFORE any service code is imported,
because shared/queue.py, shared/storage.py, and shared/database.py
all call get_settings() at module level.
"""
import os
import sys

import pytest

# Environment variables required by shared.config.Settings
os.environ.update({
    "DATABASE_URL": "postgresql://test:test@localhost:5432/test",
    "REDIS_URL": "redis://localhost:6379/0",
    "MINIO_ENDPOINT": "localhost:9000",
    "MINIO_ACCESS_KEY": "minioadmin",
    "MINIO_SECRET_KEY": "minioadmin",
    "LOG_LEVEL": "WARNING",
    "LOG_FORMAT": "text",
    "ENVIRONMENT": "test",
    # auth/users.py refuses to import without a JWT secret; any value works
    # for tests that only import router modules
    "JWT_SECRET": "test-only-secret",
    # Links to the web app need a domain (Settings.app_url raises without)
    "DOMAIN_NAME": "connect.example.org",
})

# Add shared library to sys.path so `from shared.config import ...` works
# even when the package isn't pip-installed
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHARED_SRC = os.path.join(REPO_ROOT, "shared")
if SHARED_SRC not in sys.path:
    sys.path.insert(0, SHARED_SRC)


# A small Dutch file made for the tests. The real Dutch file is never used
# for wording: a volunteer may reword any translation in it.
TEST_PO_FILE = '''
msgid ""
msgstr ""
"Language: nl\\n"
"Plural-Forms: nplurals=2; plural=(n != 1);\\n"
"Content-Type: text/plain; charset=utf-8\\n"

msgid "Site"
msgstr "Locatie"

#, python-format
msgid "detected at %(site)s"
msgstr "gezien bij %(site)s"

#, python-format
msgid "%(species)s detected!"
msgstr "%(species)s gezien!"

#, python-format
msgid "%(project)s: %(species)s detected at %(site)s"
msgstr "%(project)s: %(species)s gezien bij %(site)s"

msgid "Unknown"
msgstr "Onbekend"

msgid "View images"
msgstr "Bekijk foto's"

#, fuzzy
msgid "Time"
msgstr "Tijdstip"

msgid "Date"
msgstr ""
'''


@pytest.fixture
def dutch(tmp_path, monkeypatch):
    """Make "nl" read TEST_PO_FILE instead of the real Dutch translations."""
    from shared import email_renderer, i18n

    folder = tmp_path / "nl" / "LC_MESSAGES"
    folder.mkdir(parents=True)
    (folder / "messages.po").write_text(TEST_PO_FILE, encoding="utf-8")
    monkeypatch.setattr(i18n, "LOCALES_DIR", tmp_path)
    i18n.translations.cache_clear()
    email_renderer._jinja_env.cache_clear()
    yield
    i18n.translations.cache_clear()
    email_renderer._jinja_env.cache_clear()


# --- The fake language ------------------------------------------------------

FAKE_LANGUAGE = "fake"


@pytest.fixture(scope="session")
def fake_po_file():
    """Every text the code has, translated to itself between brackets.

    The texts are collected the way scripts/update-translation-files.sh does
    it, so a text that tool cannot find (an f-string inside `_()`) has no
    brackets here either.
    """
    from io import BytesIO

    from babel.messages.catalog import Catalog
    from babel.messages.extract import extract_from_dir
    from babel.messages.frontend import parse_mapping_cfg
    from babel.messages.pofile import write_po

    with open(os.path.join(REPO_ROOT, "babel.cfg"), encoding="utf-8") as handle:
        method_map, options_map = parse_mapping_cfg(handle)

    def wanted(folder):
        return not os.path.basename(folder).startswith((".", "_", "node_modules"))

    catalog = Catalog(locale="en")
    for _file, _line, text, _comments, _context in extract_from_dir(
        REPO_ROOT, method_map, options_map, directory_filter=wanted,
    ):
        forms = text if isinstance(text, tuple) else (text,)
        fake = tuple(f"⟦{form}⟧" for form in forms)
        catalog.add(text, fake if isinstance(text, tuple) else fake[0])
    buffer = BytesIO()
    write_po(buffer, catalog)
    return buffer.getvalue()


@pytest.fixture
def fake_language(fake_po_file, tmp_path, monkeypatch):
    """The server's twin of the fake language in the browser: a language in
    which every text that goes through the translate function stands between
    ⟦ and ⟧. What stands outside them was forgotten, see `words_outside`."""
    from shared import email_renderer, i18n

    folder = tmp_path / FAKE_LANGUAGE / "LC_MESSAGES"
    folder.mkdir(parents=True)
    (folder / "messages.po").write_bytes(fake_po_file)
    monkeypatch.setattr(i18n, "LOCALES_DIR", tmp_path)
    i18n.translations.cache_clear()
    email_renderer._jinja_env.cache_clear()
    yield FAKE_LANGUAGE
    i18n.translations.cache_clear()
    email_renderer._jinja_env.cache_clear()


@pytest.fixture
def words_outside():
    """`words_outside(text, *values)`: the words of a message that did not go
    through the translate function. `values` are what may stand there: names,
    links, dates, and "AddaxAI Connect"."""
    import re

    def words(text, *values):
        depth, outside = 0, []
        for character in text:
            if character == "⟦":
                depth += 1
            elif character == "⟧":
                depth -= 1
                outside.append(" ")
            elif depth == 0:
                outside.append(character)
        assert depth == 0, "a bracket is missing"
        rest = re.sub(r"https?://\S+", " ", "".join(outside))
        for value in sorted(("AddaxAI", "Connect", *map(str, values)), key=len, reverse=True):
            rest = rest.replace(value, " ")
        return re.findall(r"[^\W\d_]+", rest)

    return words
