from __future__ import annotations

from jarvis.contracts import Locator

# Anchors for WhatsApp Web UI parts, verified against live V-01 & V-05 snapshots.

QR_INDICATOR = Locator(
    role="button",
    name_regex=r"Link with phone number|Log in with phone number",
)

# Real WhatsApp Web search textbox has empty/Search name; composer always starts with "Type a message".
SEARCH_BOX = Locator(
    role="textbox",
    name_regex=r"^(?!Type a message).*$",
    nth=0,
)

# Real WhatsApp Web header is `button "Contact info <name>"` inside `#main header` (heading in mock).
CHAT_HEADER_BUTTON = Locator(
    role="button",
    name_regex=r"^Contact info ",
)

CHAT_HEADER = Locator(
    role="heading",
    scope_selector="#main header",
)

COMPOSER = Locator(
    role="textbox",
    name_regex=r"^Type a message",
)

SEND_BUTTON = Locator(
    role="button",
    name="Send",
)

MESSAGE_LIST_SCOPE = "#main"
