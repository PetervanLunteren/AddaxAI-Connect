"""
The server's translations (shared/i18n.py): which text a reader gets.

The Dutch texts come from the small file of the `dutch` fixture
(tests/conftest.py), never from the real Dutch file.
"""
from datetime import datetime

import pytest
from babel.messages.pofile import read_po

from shared import i18n

class TestTranslations:
    def test_a_translated_text(self, dutch):
        assert i18n.translations("nl").gettext("Site") == "Locatie"

    def test_a_text_without_translation_is_english(self, dutch):
        assert i18n.translations("nl").gettext("Date") == "Date"
        assert i18n.translations("nl").gettext("Never seen before") == "Never seen before"

    def test_a_fuzzy_text_is_english(self, dutch):
        # The English changed since the translation was made
        assert i18n.translations("nl").gettext("Time") == "Time"

    def test_english_reads_no_file(self, dutch):
        assert i18n.translations("en").gettext("Site") == "Site"

    @pytest.mark.parametrize("language", ["fr", "zh-Hans", "pjt", ""])
    def test_a_language_without_a_file_is_english(self, dutch, language):
        assert i18n.translations(language).gettext("Site") == "Site"


class TestFormatDate:
    DAY = datetime(2026, 8, 9, 14, 30)

    def test_english(self):
        assert i18n.format_date(self.DAY, "en") == "Sun, Aug 9, 2026"

    def test_dutch(self):
        assert i18n.format_date(self.DAY, "nl") == "zo 9 aug 2026"

    def test_a_tag_with_a_script(self):
        assert "2026" in i18n.format_date(self.DAY, "zh-Hans")

    @pytest.mark.parametrize("language", ["pjt", "x-noongar", ""])
    def test_an_unknown_language_is_english(self, language):
        assert i18n.format_date(self.DAY, language) == "Sun, Aug 9, 2026"

    def test_month(self):
        assert i18n.format_month(self.DAY, "en") == "August 2026"
        assert i18n.format_month(self.DAY, "nl") == "augustus 2026"

    def test_period(self):
        monday, sunday = datetime(2026, 8, 3), datetime(2026, 8, 9)
        # Babel puts thin spaces around its dash
        assert i18n.format_period(monday, sunday, "en").replace("\u2009", " ") == "Aug 3 – 9, 2026"
        assert i18n.format_period(monday, sunday, "nl") == "3–9 aug 2026"

    def test_period_over_new_year_names_both_years(self):
        period = i18n.format_period(datetime(2025, 12, 29), datetime(2026, 1, 4), "en")
        assert "2025" in period and "2026" in period


class TestFormatNumber:
    def test_per_language(self):
        assert i18n.format_number(1234.5, "en") == "1,234.5"
        assert i18n.format_number(1234.5, "nl") == "1.234,5"

    def test_an_unknown_language_is_english(self):
        assert i18n.format_number(1234, "pjt") == "1,234"


class TestTranslationFiles:
    """The form of the real files, never how complete they are. A missing
    translation is not an error, a broken file is."""

    PO_FILES = sorted(i18n.LOCALES_DIR.glob("*/LC_MESSAGES/messages.po"))

    def test_every_language_but_english_has_a_file(self):
        folders = {path.parent.parent.name for path in self.PO_FILES}
        expected = {i18n._babel_name(code) for code in i18n.LANGUAGES if code != i18n.ENGLISH}
        assert folders == expected

    @pytest.mark.parametrize("po_file", PO_FILES, ids=lambda path: path.parent.parent.name)
    def test_file_reads_and_placeholders_match(self, po_file):
        with po_file.open(encoding="utf-8") as handle:
            catalog = read_po(handle)
        problems = [
            (message.id, str(error))
            for message, errors in catalog.check()
            for error in errors
        ]
        assert problems == []
