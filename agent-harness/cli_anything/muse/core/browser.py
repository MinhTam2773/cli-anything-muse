"""Playwright backend: drives the real muse.ai page with a saved login."""

from __future__ import annotations

import os
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from . import parse
from . import selectors as _sel
from .selectors import (
    EXTRACT_MESSAGES_JS,
    EXTRACT_SIDE_CHATS_JS,
    EXTRACT_SPACES_JS,
    EXTRACT_STATUS_PANEL_JS,
    MUSE_URL,
    SELECTORS,
)


class NotSignedIn(RuntimeError):
    pass


def default_profile_dir() -> Path:
    return Path.home() / ".cli-anything-muse" / "profile"


def doctor(profile_dir: str | Path | None = None) -> dict[str, Any]:
    profile = Path(profile_dir).expanduser() if profile_dir else default_profile_dir()
    result: dict[str, Any] = {
        "profile_dir": str(profile),
        "profile_exists": profile.exists(),
        "url": MUSE_URL,
        "playwright_available": False,
        "notes": [],
    }
    try:
        import playwright  # noqa: F401

        result["playwright_available"] = True
    except Exception as exc:  # pragma: no cover - depends on environment
        result["notes"].append(f"playwright import failed: {exc}. Run: pip install playwright && playwright install chromium")
    if not profile.exists():
        result["notes"].append("No saved login yet. Run: cli-anything-muse auth login")
    return result


@contextmanager
def browser_session(
    profile_dir: str | Path | None = None,
    headless: bool = True,
    browser_channel: str | None = None,
) -> Iterator[Any]:
    """Launch a persistent Chromium/Edge/Chrome context and yield a page on muse.ai."""
    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import sync_playwright
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("playwright is required: pip install playwright && playwright install chromium") from exc

    user_data_dir = Path(profile_dir).expanduser() if profile_dir else default_profile_dir()
    user_data_dir.mkdir(parents=True, exist_ok=True)
    pw = sync_playwright().start()
    context = None
    errors: list[str] = []
    try:
        exe = os.environ.get("MUSE_CLI_CHROMIUM_PATH")
        channels = [None] if exe else ([browser_channel] if browser_channel else ["msedge", "chrome", None])
        for channel in channels:
            try:
                kwargs: dict[str, Any] = {"headless": headless, "viewport": {"width": 1400, "height": 900}}
                if exe:
                    kwargs["executable_path"] = exe
                if channel:
                    kwargs["channel"] = channel
                context = pw.chromium.launch_persistent_context(str(user_data_dir), **kwargs)
                break
            except PlaywrightError as exc:
                errors.append(f"{channel or 'bundled-chromium'}: {exc}")
        if context is None:
            raise RuntimeError("could not launch a browser: " + " | ".join(errors))
        page = context.pages[0] if context.pages else context.new_page()
        yield page
    finally:
        if context is not None:
            context.close()
        pw.stop()


def muse_url() -> str:
    return os.environ.get("MUSE_CLI_URL", _sel.MUSE_URL)


def _open_chat(page: Any, timeout_ms: int = 30000) -> None:
    page.goto(muse_url(), wait_until="domcontentloaded")
    try:
        page.wait_for_selector(SELECTORS["composer"], timeout=timeout_ms)
    except Exception as exc:
        raise NotSignedIn("Muse chat did not load. Sign in first with: cli-anything-muse auth login") from exc


def _messages(page: Any) -> list[parse.Message]:
    return parse.parse_messages(page.evaluate(EXTRACT_MESSAGES_JS, SELECTORS["message_item"]))


def _wait_for_history(page: Any, timeout_s: float = 15.0, poll_ms: int = 1000, stable_polls: int = 3) -> list[parse.Message]:
    """Muse renders the composer first and loads chat history a moment later.

    Wait until the message count has stopped changing, so a snapshot taken
    before sending is the real history, not an empty list.
    """
    counts: list[int] = []
    msgs: list[parse.Message] = []
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        msgs = _messages(page)
        counts.append(len(msgs))
        if len(counts) > stable_polls and counts[-1] > 0 and len(set(counts[-(stable_polls + 1):])) == 1:
            break
        page.wait_for_timeout(poll_ms)
    return msgs


def _open_side_chat(page: Any, name: str) -> None:
    rows = page.locator(SELECTORS["side_chat_row"]).filter(has_text=name)
    if rows.count() == 0:
        raise ValueError(f"no side chat named {name!r}")
    rows.first.click()
    page.wait_for_selector(SELECTORS["composer"])
    page.wait_for_timeout(1500)


# ----- commands -----

def login(profile_dir=None, browser_channel=None, wait_seconds: int = 300) -> dict[str, Any]:
    """Open a visible browser on muse.ai and wait for the person to sign in."""
    with browser_session(profile_dir, headless=False, browser_channel=browser_channel) as page:
        page.goto(muse_url(), wait_until="domcontentloaded")
        deadline = time.time() + wait_seconds
        while time.time() < deadline:
            if page.locator(SELECTORS["composer"]).count() > 0:
                page.wait_for_timeout(2000)  # let cookies settle
                return {"signed_in": True, "profile_dir": str(profile_dir or default_profile_dir())}
            page.wait_for_timeout(1000)
        return {"signed_in": False, "note": f"No chat seen within {wait_seconds}s. Run auth login again."}


def status(profile_dir=None, browser_channel=None) -> dict[str, Any]:
    with browser_session(profile_dir, browser_channel=browser_channel) as page:
        try:
            _open_chat(page, timeout_ms=20000)
        except NotSignedIn:
            return {"signed_in": False}
        return {"signed_in": True, "messages_visible": len(_wait_for_history(page))}


def history(limit: int = 10, side_chat: str | None = None, profile_dir=None, browser_channel=None) -> list[dict]:
    with browser_session(profile_dir, browser_channel=browser_channel) as page:
        _open_chat(page)
        if side_chat:
            _open_side_chat(page, side_chat)
        msgs = _wait_for_history(page)
        return [m.to_dict() for m in msgs[-limit:]]


def ask(
    prompt: str,
    side_chat: str | None = None,
    timeout_s: int = 180,
    poll_s: float = 2.0,
    stable_polls: int = 3,
    send_timeout_s: float = 20.0,
    profile_dir=None,
    browser_channel=None,
) -> dict[str, Any]:
    """Send `prompt` (already wrapped by safety.wrap_prompt) and wait for Mumu's full reply.

    Only assistant messages that come after our own sent message count as the
    reply, so old history that loads late is never mistaken for an answer.
    """
    with browser_session(profile_dir, browser_channel=browser_channel) as page:
        _open_chat(page)
        if side_chat:
            _open_side_chat(page, side_chat)
        before = {m.id for m in _wait_for_history(page)}
        box = page.locator(SELECTORS["composer"])
        box.click()
        box.fill(prompt)
        box.press("Enter")

        # Confirm our message actually landed in the chat.
        sent_at = None
        send_deadline = time.time() + send_timeout_s
        while time.time() < send_deadline:
            page.wait_for_timeout(500)
            sent_at = parse.find_sent_prompt(_messages(page), prompt, before)
            if sent_at is not None:
                break
        if sent_at is None:
            raise RuntimeError(
                f"the prompt did not appear in the chat within {send_timeout_s:.0f}s; it may not have been sent"
            )

        seen: list[str] = []
        deadline = time.time() + timeout_s
        replies: list[parse.Message] = []
        while time.time() < deadline:
            page.wait_for_timeout(int(poll_s * 1000))
            replies = parse.replies_after_prompt(_messages(page), prompt, before)
            seen.append("\n\n".join(m.text for m in replies))
            if parse.reply_is_settled(seen, stable_polls):
                break
        else:
            return {"complete": False, "reply": seen[-1] if seen else "", "messages": [m.to_dict() for m in replies],
                    "note": f"Reply still changing after {timeout_s}s; read it later with: chat latest"}
        return {"complete": True, "reply": seen[-1], "messages": [m.to_dict() for m in replies]}


def side_chats(profile_dir=None, browser_channel=None) -> list[dict]:
    with browser_session(profile_dir, browser_channel=browser_channel) as page:
        _open_chat(page)
        page.wait_for_timeout(1500)
        return page.evaluate(EXTRACT_SIDE_CHATS_JS, SELECTORS["side_chat_row"])


def tasks(profile_dir=None, browser_channel=None, timeout_s: float = 15.0) -> dict[str, Any]:
    """Read the agent panel. It renders empty at first and fills in a few seconds later."""
    with browser_session(profile_dir, browser_channel=browser_channel) as page:
        _open_chat(page)
        text = None
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            text = page.evaluate(EXTRACT_STATUS_PANEL_JS, SELECTORS["status_panel"])
            if text and parse.panel_looks_loaded(text):
                break
            page.wait_for_timeout(1000)
        result = parse.parse_status_panel(text)
        if text is None:
            result["note"] = "Agent panel not found. Open the agent panel on muse.ai once (it stays open), then retry."
        elif not parse.panel_looks_loaded(text):
            result["note"] = "Agent panel found but empty after waiting. It may be collapsed; open it on muse.ai and retry."
        return result


def spaces(profile_dir=None, browser_channel=None) -> list[dict]:
    with browser_session(profile_dir, browser_channel=browser_channel) as page:
        _open_chat(page)
        page.wait_for_timeout(1500)
        return parse.parse_spaces(page.evaluate(EXTRACT_SPACES_JS, SELECTORS["space_nav"]))


def debug_counts(profile_dir=None, browser_channel=None, wait_s: float = 8.0) -> dict[str, Any]:
    """Counts per selector over a few seconds (no message content), for fixing selectors."""
    with browser_session(profile_dir, browser_channel=browser_channel) as page:
        _open_chat(page)
        samples = []
        deadline = time.time() + wait_s
        while time.time() < deadline:
            panel = page.evaluate(EXTRACT_STATUS_PANEL_JS, SELECTORS["status_panel"])
            samples.append({
                "t": round(wait_s - (deadline - time.time()), 1),
                **{k: page.locator(v).count() for k, v in SELECTORS.items() if k != "login_button"},
                "status_panel_text_len": None if panel is None else len(panel),
            })
            page.wait_for_timeout(2000)
        return {"url": page.url, "samples": samples}
