"""Make what the Languages page of the docs shows, one file per language.

It comes from the files the app itself uses: the list of languages, the texts
of the web app and those of the emails and Telegram messages. And from the
glossary, which this app shares with AddaxAI and which is in that repo. So
nobody updates the page by hand. docs/assets/translations.js
shows it.

Run before `mkdocs serve` or `mkdocs build` (.github/workflows/deploy-docs.yml
does). It needs nothing but mkdocs-material, which brings Babel. A script and
not an MkDocs hook, so it keeps working with another docs tool.
"""
import csv
import io
import json
import re
from pathlib import Path
from typing import Iterator
from urllib.request import urlopen

from babel.messages.pofile import read_po

REPO = Path(__file__).resolve().parent.parent
FRONTEND = REPO / "services/frontend/src"
OUT = REPO / "docs/assets/translations"
GLOSSARY = "https://raw.githubusercontent.com/PetervanLunteren/AddaxAI/main/glossary.csv"

Pair = tuple[str, str]  # English, translation


def languages() -> dict[str, str]:
    """Every language except English, with its own name: {"nl": "Nederlands"}."""
    source = (FRONTEND / "languages.ts").read_text(encoding="utf-8")
    names = dict(re.findall(r"^  '?([\w-]+)'?: '(.+)',$", source, re.MULTILINE))
    if names.pop("en", None) is None or not names:
        raise ValueError("Could not read the languages from languages.ts")
    return names


def app_texts(code: str) -> dict[str, str]:
    """The texts of the web app by key: {"sites.empty.title": "No sites yet"}."""

    def flat(node: dict, prefix: str = "") -> Iterator[Pair]:
        for key, value in node.items():
            if isinstance(value, dict):
                yield from flat(value, f"{prefix}{key}.")
            else:
                yield prefix + key, value

    path = FRONTEND / "locales" / code / "translation.json"
    return dict(flat(json.loads(path.read_text(encoding="utf-8"))))


def app_pairs(code: str, english: dict[str, str]) -> Iterator[Pair]:
    for key, text in app_texts(code).items():
        # A language with more plural forms than English has no English of its own
        yield english.get(key) or english[re.sub(r"_[a-z]+$", "_other", key)], text


def message_pairs(code: str) -> Iterator[Pair]:
    """The texts of the emails and the Telegram messages."""
    path = REPO / "shared/shared/locales" / code.replace("-", "_") / "LC_MESSAGES/messages.po"
    with path.open(encoding="utf-8") as handle:
        catalog = read_po(handle)
    for message in catalog:
        if not message.id or message.fuzzy:
            continue
        if isinstance(message.id, tuple):  # singular and plural
            pairs = [(message.id[0], message.string[0]), (message.id[1], message.string[-1])]
        else:
            pairs = [(message.id, message.string)]
        for pair in pairs:
            # Write %(name)s as the web app does, {{name}}
            yield tuple(re.sub(r"%\((\w+)\)s", r"{{\1}}", text).replace("%%", "%") for text in pair)


def main() -> None:
    with urlopen(GLOSSARY, timeout=30) as response:
        glossary = list(csv.DictReader(io.StringIO(response.read().decode("utf-8"), newline="")))
    english = app_texts("en")
    names = languages()

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "languages.json").write_text(json.dumps(names), encoding="utf-8")
    for code in names:
        rows = [
            {"english": row["term"], "meaning": row["explanation"], "translation": row[code]}
            for row in glossary
            if row[code]
        ]
        # The same sentence can sit in several places of the app. One row each.
        texts = dict.fromkeys([*app_pairs(code, english), *message_pairs(code)])
        data = {
            # The rows in brackets say how the app talks, the others are words
            "style": [row for row in rows if row["english"].startswith("(")],
            "words": [row for row in rows if not row["english"].startswith("(")],
            "texts": [{"english": source, "translation": text} for source, text in texts if text],
        }
        (OUT / f"{code}.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        print(f"{code}: {len(data['words'])} words, {len(data['texts'])} texts")


if __name__ == "__main__":
    main()
