"""DOM selectors and in-page extraction scripts for muse.ai.

Muse has no public API, so the harness reads the same page a person sees.
Everything that depends on Muse's markup lives in this file, so a Muse UI
change is fixed here and nowhere else. Mapped against muse.ai on 2026-11-28.
"""

from __future__ import annotations

MUSE_URL = "https://muse.ai/"

SELECTORS = {
    # The chat composer (a textarea; Enter sends).
    "composer": 'textarea[aria-label="Message"]',
    # The message list and each message inside it.
    "message_log": '[role="log"][aria-label="Chat messages"]',
    "message_item": '[role="log"][aria-label="Chat messages"] [data-message-item="true"]',
    # Left sidebar rows for side chats.
    "side_chat_row": '[data-testid="hatch-thread-row"]',
    # Right panel with the agent status, scheduled tasks and today's activity.
    "status_panel": '[data-testid="hatch-status-panel-sliding-surface"]',
    # Saved spaces (Muse "artifacts") in the dock; the testid suffix is hex of "space:<slug>".
    "space_nav": '[data-testid^="hatch-nav-artifact-"], [data-testid^="hatch-dock-overflow-artifact-"]',
    # Present on the landing page when signed out.
    "login_button": 'a:has-text("Log in"), button:has-text("Log in")',
}

# Returns [{id, role, text}] for every message currently rendered.
EXTRACT_MESSAGES_JS = """
(sel) => [...document.querySelectorAll(sel)].map(el => ({
  id: el.dataset.messageId || '',
  role: el.dataset.messageRole || '',
  text: (el.innerText || '').trim(),
}))
"""

# Returns [{title}] for side chat rows.
EXTRACT_SIDE_CHATS_JS = """
(sel) => [...document.querySelectorAll(sel)].map(el => ({
  title: (el.innerText || '').trim().split('\\n')[0],
  unread: !!el.querySelector('[data-testid="hatch-side-chat-unread-indicator"]'),
}))
"""

# Returns the status panel's visible text, or null when it is closed.
EXTRACT_STATUS_PANEL_JS = """
(sel) => { const el = document.querySelector(sel); return el ? el.innerText : null; }
"""

# Returns [{testid, label}] for saved spaces in the dock.
EXTRACT_SPACES_JS = """
(sel) => [...document.querySelectorAll(sel)].map(el => {
  const btn = el.matches('button') ? el : el.querySelector('button[aria-label]');
  return { testid: el.dataset.testid || '', label: (btn && btn.getAttribute('aria-label')) || (el.innerText || '').trim() };
})
"""


def selector_report() -> dict:
    return {"url": MUSE_URL, "selectors": dict(SELECTORS)}
