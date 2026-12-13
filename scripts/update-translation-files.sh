#!/bin/bash
# Bring the translation files in line with the English texts in the code.
#
# Run by the translation-partner skill before a release, not during normal
# work: English lives in the code, so the app never needs fresh files in
# between, and the files then change in one commit per release. See
# "Translations" in DEVELOPERS.md.
#
# Server: collects the texts of emails and Telegram messages into
# shared/shared/locales/messages.pot and updates every language's .po file.
# A text whose English changed keeps its old translation, marked fuzzy with
# the old English beside it, and shows English until it is redone.
#
# Browser: i18next-cli collects the texts into src/locales/en and empties
# the translation of every text whose English changed.
#
# Usage: bash scripts/update-translation-files.sh
#   PYBABEL=/path/to/pybabel to use another Babel than the one on the PATH.
set -euo pipefail

cd "$(dirname "$0")/.."
PYBABEL="${PYBABEL:-pybabel}"
LOCALES=shared/shared/locales

"$PYBABEL" extract -F babel.cfg \
  --ignore-dirs node_modules --ignore-dirs '.*' --ignore-dirs '_*' \
  --add-location=file --sort-by-file --no-wrap \
  --project "AddaxAI Connect" --copyright-holder "Addax Data Science" \
  --msgid-bugs-address "https://github.com/PetervanLunteren/AddaxAI-Connect/issues" \
  -o "$LOCALES/messages.pot" .

"$PYBABEL" update -i "$LOCALES/messages.pot" -d "$LOCALES" \
  --previous --ignore-obsolete --no-wrap --ignore-pot-creation-date

(cd services/frontend && npm run --silent translations)
