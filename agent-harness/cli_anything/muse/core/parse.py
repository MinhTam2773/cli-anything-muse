"""Pure functions that turn raw page data into structured results.

Nothing here touches a browser, so it is fully unit-tested.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass

_USER_PREFIX = re.compile(r"^\s*You:\s*", re.IGNORECASE)
# Action-row labels Muse renders inside a message bubble.
_TRAILING_UI = ("Copy response", "Reply", "React", "More options")


@dataclass
class Message:
    id: str
    role: str  # "user" | "assistant"
    text: str

    def to_dict(self) -> dict:
        return asdict(self)


def clean_text(role: str, text: str) -> str:
    text = (text or "").strip()
    if role == "user":
        text = _USER_PREFIX.sub("", text)
    lines = [ln for ln in text.splitlines() if ln.strip() not in _TRAILING_UI]
    return "\n".join(lines).strip()


def parse_messages(raw: list[dict]) -> list[Message]:
    out: list[Message] = []
    for item in raw or []:
        role = (item.get("role") or "").lower()
        if role not in ("user", "assistant"):
            continue
        out.append(Message(id=item.get("id") or "", role=role, text=clean_text(role, item.get("text", ""))))
    return out


def new_assistant_messages(before_ids: set[str], messages: list[Message]) -> list[Message]:
    """Assistant messages that were not on the page before we sent ours."""
    return [m for m in messages if m.role == "assistant" and m.id not in before_ids]


def _prompt_key(prompt: str) -> str:
    """A whitespace-normalized tail of the prompt, used to spot our own message."""
    flat = " ".join((prompt or "").split())
    return flat[-60:]


def find_sent_prompt(messages: list[Message], prompt: str, before_ids: set[str]) -> int | None:
    """Index of our just-sent user message, or None if it has not appeared yet."""
    key = _prompt_key(prompt)
    if not key:
        return None
    for i in range(len(messages) - 1, -1, -1):
        m = messages[i]
        if m.role == "user" and m.id not in before_ids and key in " ".join(m.text.split()):
            return i
    return None


def replies_after_prompt(messages: list[Message], prompt: str, before_ids: set[str]) -> list[Message]:
    """Assistant messages after our sent prompt. Empty until the prompt shows up."""
    idx = find_sent_prompt(messages, prompt, before_ids)
    if idx is None:
        return []
    return [m for m in messages[idx + 1:] if m.role == "assistant" and m.id not in before_ids]


def panel_looks_loaded(text: str | None) -> bool:
    return bool(text) and re.search(r"scheduled tasks?|\btoday\b", text, re.IGNORECASE) is not None


def reply_is_settled(history: list[str], stable_polls: int = 3) -> bool:
    """True when the reply text has stopped changing for `stable_polls` polls.

    `history` holds the joined reply text at each poll, oldest first. Muse
    streams text and posts short "working on it" notes before the answer, so
    an empty or still-growing reply is never settled.
    """
    if stable_polls < 1:
        raise ValueError("stable_polls must be >= 1")
    if len(history) < stable_polls + 1:
        return False
    tail = history[-(stable_polls + 1):]
    return bool(tail[-1].strip()) and all(t == tail[-1] for t in tail)


_TIME = re.compile(r"^\d{1,2}:\d{2}\s?(am|pm)$", re.IGNORECASE)
_DAY = re.compile(
    r"^(yesterday|monday|tuesday|wednesday|thursday|friday|saturday|sunday"
    r"|(mon|tue|wed|thu|fri|sat|sun)[a-z]*,?\s+[a-z]{3,9}\s+\d{1,2}(,\s*\d{4})?"
    r"|[a-z]{3,9}\s+\d{1,2}(,\s*\d{4})?)$",
    re.IGNORECASE,
)


def parse_status_panel(text: str | None) -> dict:
    """Split the right-hand status panel into agent, scheduled tasks and today's activity.

    Scheduled rows are two lines (title, when). The panel shows only the next
    few; `scheduled_count` is Muse's total. Activity rows are a title, zero or
    more detail lines, then a time like "9:48 am", grouped under day headers
    such as "Yesterday".
    """
    result = {"agent": None, "state": None, "scheduled_count": None, "scheduled": [], "today": []}
    if not text:
        return result
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if lines:
        result["agent"] = lines[0]
    if len(lines) > 1:
        result["state"] = lines[1]
    section = None
    pending: str | None = None  # scheduled: title waiting for its "when" line
    buf: list[str] = []  # activity: lines of the current row
    day = "Today"
    for ln in lines[2:]:
        m = re.match(r"^(\d+)\s+scheduled tasks?$", ln, re.IGNORECASE)
        if m:
            result["scheduled_count"] = int(m.group(1))
            section, pending = "scheduled", None
            continue
        if ln.lower() == "today":
            section, pending, buf, day = "today", None, [], "Today"
            continue
        if ln.lower().startswith("see all"):
            continue
        if section == "scheduled":
            if pending is None:
                pending = ln
            else:
                result["scheduled"].append({"title": pending, "when": ln})
                pending = None
        elif section == "today":
            if _TIME.match(ln):
                if buf:
                    result["today"].append({"title": buf[0], "detail": " ".join(buf[1:]) or None,
                                            "time": ln, "day": day})
                buf = []
            elif not buf and _DAY.match(ln):
                day = ln
            else:
                buf.append(ln)
    if section == "scheduled" and pending is not None:
        result["scheduled"].append({"title": pending, "when": None})
    if buf:
        result["today"].append({"title": buf[0], "detail": " ".join(buf[1:]) or None, "time": None, "day": day})
    count = result["scheduled_count"]
    if count is not None and count > len(result["scheduled"]):
        result["scheduled_note"] = (
            f"Muse's panel shows the next {len(result['scheduled'])} of {count} scheduled tasks."
        )
    return result


def decode_space_testid(testid: str) -> str | None:
    """`hatch-nav-artifact-73706163653a...` -> `todo-cleanup` (hex of `space:<slug>`)."""
    m = re.search(r"artifact-([0-9a-f]+)$", testid or "")
    if not m:
        return None
    try:
        decoded = bytes.fromhex(m.group(1)).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        return None
    return decoded.split(":", 1)[1] if decoded.startswith("space:") else decoded


def parse_spaces(raw: list[dict]) -> list[dict]:
    seen: set[str] = set()
    out = []
    for item in raw or []:
        slug = decode_space_testid(item.get("testid", ""))
        if not slug or slug in seen:
            continue
        seen.add(slug)
        out.append({"slug": slug, "title": (item.get("label") or slug).strip()})
    return out
