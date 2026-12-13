"""Tests for shared.email_renderer._html_to_text conversion."""
from shared.email_renderer import _html_to_text


class TestHtmlToText:
    """Verify HTML-to-text regex conversions."""

    def test_strips_html_tags(self):
        assert "hello" in _html_to_text("<b>hello</b>")
        assert "<b>" not in _html_to_text("<b>hello</b>")

    def test_removes_style_tags(self):
        html = "<style>body{color:red}</style>Hello"
        result = _html_to_text(html)
        assert "color" not in result
        assert "Hello" in result

    def test_removes_script_tags(self):
        html = "<script>alert('xss')</script>Safe"
        result = _html_to_text(html)
        assert "alert" not in result
        assert "Safe" in result

    def test_converts_links(self):
        html = '<a href="https://example.com">Click here</a>'
        result = _html_to_text(html)
        assert "Click here" in result
        assert "https://example.com" in result

    def test_decodes_html_entities(self):
        html = "Tom &amp; Jerry &lt;3&gt;"
        result = _html_to_text(html)
        assert "Tom & Jerry <3>" in result

    def test_decodes_entities_the_templates_and_jinja_write(self):
        # Jinja escapes a quote in a name to &#34;
        assert _html_to_text("<p>&middot; The &#34;big&#34; oak</p>") == '· The "big" oak'

    def test_an_escaped_tag_in_a_name_is_kept_as_text(self):
        assert _html_to_text("<p>&lt;north&gt; ridge</p>") == "<north> ridge"

    def test_the_cells_of_a_row_read_on_one_line(self):
        html = """<table>
            <tr>
                <td style="x">Site</td>
                <td>North ridge</td>
            </tr>
            <tr><td>Count</td><td>2</td></tr>
        </table>"""
        lines = [line for line in _html_to_text(html).split("\n") if line]
        assert lines == ["Site North ridge", "Count 2"]

    def test_the_title_is_not_part_of_the_message(self):
        assert _html_to_text("<title>Demo</title><p>Hello</p>") == "Hello"

    def test_line_breaks_in_a_message_are_kept(self):
        assert _html_to_text("<p>Change the batteries\nand bring tape</p>") == (
            "Change the batteries\nand bring tape"
        )


class TestLabelsRemovedEmail:
    """The email a rule owner gets when labels left a project."""

    def _render(self, **context):
        from shared.email_renderer import render_email

        values = dict(
            project_name="Namibia", labels=["porcupine"], rules_updated=0, rules_deleted=0,
            notifications_url="https://connect.example.org/projects/4/notifications",
        )
        values.update(context)
        return render_email("labels_removed.html", **values)

    def test_one_label_and_one_updated_rule(self):
        html, text = self._render(rules_updated=1)
        assert "This label no longer exists" in text
        assert "porcupine" in text
        assert "1 of your notifications no longer uses it and still works for its other labels" in text
        assert "deleted" not in text
        assert "https://connect.example.org/projects/4/notifications" in html

    def test_several_labels_and_deleted_rules(self):
        # The labels arrive as shown names (shared.label_names).
        _, text = self._render(labels=["Red deer", "Wolf"], rules_updated=2, rules_deleted=3)
        assert "These labels no longer exist" in text
        assert "Red deer" in text
        assert "2 of your notifications no longer use them and still work for their other labels" in text
        assert "3 notifications had no other label and were deleted" in text

    def test_one_deleted_rule(self):
        _, text = self._render(rules_deleted=1)
        assert "1 notification had no other label and was deleted" in text
        assert "of your notifications" not in text


class TestDetectionAlertEmail:
    """The first email with translations."""

    def _render(self, language):
        from shared.email_renderer import render_email

        return render_email(
            "detection_alert.html", language=language,
            project_name="Namibia", species_display="Wolf", site_label="North <gate>",
            time_label="14:30:00", date_label="Sun, 09 Aug 2026",
            confidence_label="90%", count=2,
            images_url="https://connect.example.org/projects/4/images?species=wolf",
            settings_url="https://connect.example.org/projects/4/notifications",
        )

    def test_english_reads_as_it_always_did(self):
        html, text = self._render("en")
        assert text == (
            "AddaxAI\n\nConnect\n\n"
            "Namibia\n========================================\n\n"
            "Detection alert\n\nSun, 09 Aug 2026\n\n"
            "Wolf\n\ndetected at North <gate>\n\n"
            "Site North <gate>\n\nTime 14:30:00\n\nDate Sun, 09 Aug 2026\n\n"
            "Count 2\n\nConfidence 90%\n\n"
            "View images (https://connect.example.org/projects/4/images?species=wolf)\n\n"
            "This alert comes from one of your detection alert rules.\n"
            "Manage alert rules (https://connect.example.org/projects/4/notifications)\n\n"
            "AddaxAI Connect\n\nCamera trap image processing platform"
        )
        assert '<html lang="en">' in html

    def test_dutch_in_html_and_in_plain_text(self, dutch):
        html, text = self._render("nl")
        assert "gezien bij North &lt;gate&gt;" in html
        assert "gezien bij North <gate>" in text
        assert "Locatie North <gate>" in text
        assert "Bekijk foto's (https://" in text
        assert '<html lang="nl">' in html

    def test_a_text_without_dutch_stays_english(self, dutch):
        _, text = self._render("nl")
        assert "Time 14:30:00" in text   # fuzzy in the test file
        assert "Date Sun, 09 Aug 2026" in text   # empty in the test file
        assert "Manage alert rules" in text   # not in the test file

    def test_a_language_without_translations_is_english(self):
        assert self._render("pjt")[1] == self._render("en")[1]
