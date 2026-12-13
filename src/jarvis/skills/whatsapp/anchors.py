from __future__ import annotations

from jarvis.contracts import Locator

# Anchors for WhatsApp Web UI parts.
# QR_INDICATOR verified in V-01 snapshot; remaining anchors follow WhatsApp Web ARIA roles
# and will be cross-checked against V-05 captures once the owner scans the QR code.

QR_INDICATOR = Locator(
    role="button",
    name_regex=r"Link with phone number|Log in with phone number",
)

SEARCH_BOX = Locator(
    role="textbox",
    name_regex=r"Search input textbox|Search",
)

CHAT_HEADER = Locator(
    role="heading",
    scope_selector="#main header",
)

COMPOSER = Locator(
    role="textbox",
    name_regex=r"Type a message",
    scope_selector="#main footer",
)

SEND_BUTTON = Locator(
    role="button",
    name="Send",
    scope_selector="#main footer",
)

MESSAGE_LIST_SCOPE = "#main"
OUTGOING_MESSAGE_SELECTOR = "[data-outgoing='true'], .message-out"
