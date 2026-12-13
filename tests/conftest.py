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
