"""
The colours the server uses: in the emails (as names in every template, see
email_renderer.py) and for the boxes drawn on alert photos.

The web app has its own home for them, services/frontend/src/styles/index.css
and src/lib/colors.ts. Keep the two the same.
"""

# The brand, indigo. Text, buttons and links.
BRAND = "#394c76"
# The brand on a dark background, and thin lines.
BRAND_LIGHT = "#a0b7e8"
# 10% brand on white. Written out, because Outlook ignores rgba().
BRAND_TINT = "#ebedf1"

# Something is wrong.
ALERT = "#d62828"
ALERT_TINT = "#fff5f0"

# The box around each kind of detection. Light colours: a dark box sinks into
# a night photo.
BOX_COLORS = {
    "animal": BRAND_LIGHT,
    "person": "#ff8945",
    "vehicle": "#f9f871",
}
