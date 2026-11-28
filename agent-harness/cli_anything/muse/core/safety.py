"""Ask-only safety mode.

Mumu can message people, buy things and change scheduled tasks. An agent
driving this CLI should only ask and read unless the person said yes to an
action. In ask-only mode (the default) every prompt is wrapped in a short
instruction telling Mumu to answer in text and take no actions.
"""

from __future__ import annotations

import os

ALLOW_ENV = "MUSE_CLI_ALLOW_ACTIONS"

ASK_ONLY_PREFIX = (
    "[Sent by an AI agent through a command-line tool on Tam's behalf. "
    "Answer in text only. Do not send messages, buy anything, post, book, "
    "or create, change or delete scheduled tasks.]\n\n"
)


def actions_allowed(flag: bool) -> bool:
    """Actions need both the --allow-actions flag and MUSE_CLI_ALLOW_ACTIONS=1.

    The env var is something only the person sets on their own machine, so an
    agent cannot unlock actions just by adding a flag.
    """
    return bool(flag) and os.environ.get(ALLOW_ENV, "").strip() == "1"


def wrap_prompt(text: str, allow_actions: bool) -> str:
    text = (text or "").strip()
    if not text:
        raise ValueError("prompt is empty")
    return text if allow_actions else ASK_ONLY_PREFIX + text
