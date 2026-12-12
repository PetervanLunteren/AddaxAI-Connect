"""
Shared email template renderer for AddaxAI Connect.

Provides consistent HTML email generation across all services.
"""
import html
import re
from typing import Tuple
from pathlib import Path
from jinja2 import Environment, FileSystemLoader


# Set up Jinja2 template environment
TEMPLATE_DIR = Path(__file__).parent / "templates"
_jinja_env = Environment(
    loader=FileSystemLoader(str(TEMPLATE_DIR)),
    autoescape=True
)


def render_email(template_name: str, **context) -> Tuple[str, str]:
    """
    Render an email template.

    Args:
        template_name: Template file name (e.g., 'email_verification.html')
        **context: Template variables

    Returns:
        Tuple of (html_content, plain_text_content)
    """
    template = _jinja_env.get_template(template_name)
    html_content = template.render(**context)
    text_content = _html_to_text(html_content)
    return html_content, text_content


def _html_to_text(html_content: str) -> str:
    """
    The plain text of an HTML email, for mail apps that show no HTML.

    Every email has one text, its template. This makes the plain version, so
    nobody writes or translates an email twice.
    """
    text = html_content

    # Parts that are not text in the message itself
    text = re.sub(r'<(style|script|title)[^>]*>.*?</\1>', '', text, flags=re.DOTALL | re.IGNORECASE)

    # Convert links to text with URL
    text = re.sub(r'<a[^>]*href=["\']([^"\']*)["\'][^>]*>([^<]*)</a>',
                  r'\2 (\1)', text, flags=re.IGNORECASE)

    # Convert headers to text with emphasis
    text = re.sub(r'<h[1-6][^>]*>([^<]*)</h[1-6]>', r'\n\1\n' + '=' * 40 + '\n', text, flags=re.IGNORECASE)

    # The cells of one table row read on one line, "Site North ridge"
    text = re.sub(r'\s*</t[dh]>\s*<t[dh][^>]*>\s*', ' ', text, flags=re.IGNORECASE)

    # Convert paragraphs and divs to newlines
    text = re.sub(r'</?(?:p|div)[^>]*>', '\n', text, flags=re.IGNORECASE)

    # Convert line breaks
    text = re.sub(r'<br\s*/?>', '\n', text, flags=re.IGNORECASE)

    # Convert list items
    text = re.sub(r'<li[^>]*>', '\n- ', text, flags=re.IGNORECASE)

    # Remove all remaining HTML tags
    text = re.sub(r'<[^>]+>', '', text)

    # Entities last, so an escaped "<" in a name is not taken for a tag
    text = html.unescape(text).replace('\xa0', ' ')

    # Clean up whitespace
    text = re.sub(r'[ \t]+', ' ', text)  # Multiple spaces to single
    text = re.sub(r' ?\n ?', '\n', text)  # No spaces around a line break
    text = re.sub(r'\n{3,}', '\n\n', text)  # Multiple newlines to double
    return text.strip()
