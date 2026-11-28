"""Unit tests: pure parsing, safety and CLI wiring. No browser, no network."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys

import pytest

from cli_anything.muse.core import parse, safety
from cli_anything.muse.core.selectors import SELECTORS, selector_report


# ----- parse_messages / clean_text -----

def test_parse_messages_strips_user_prefix_and_ui_labels():
    raw = [
        {"id": "a", "role": "user", "text": "You:\n\nhow far is richmond"},
        {"id": "b", "role": "assistant", "text": "About 15 km.\nCopy response\nReply"},
    ]
    msgs = parse.parse_messages(raw)
    assert [m.text for m in msgs] == ["how far is richmond", "About 15 km."]
    assert [m.role for m in msgs] == ["user", "assistant"]


def test_parse_messages_skips_unknown_roles_and_handles_none():
    assert parse.parse_messages(None) == []
    assert parse.parse_messages([{"id": "x", "role": "system", "text": "hi"}]) == []


def test_parse_messages_role_is_case_insensitive():
    assert parse.parse_messages([{"id": "x", "role": "Assistant", "text": "ok"}])[0].role == "assistant"


def test_clean_text_keeps_inner_you_colon():
    assert parse.clean_text("assistant", "You: are right") == "You: are right"


def test_new_assistant_messages_excludes_old_and_user():
    msgs = parse.parse_messages([
        {"id": "1", "role": "assistant", "text": "old"},
        {"id": "2", "role": "user", "text": "q"},
        {"id": "3", "role": "assistant", "text": "new"},
    ])
    assert [m.id for m in parse.new_assistant_messages({"1"}, msgs)] == ["3"]


# ----- replies_after_prompt (only what follows our own message) -----

def _msgs(rows):
    return parse.parse_messages([{"id": i, "role": r, "text": t} for i, r, t in rows])


def test_old_history_is_never_the_reply():
    # History that loaded late (ids not in `before`) must not count as the reply.
    msgs = _msgs([("a", "assistant", "old piano search"), ("b", "user", "You:\n\n[guard]\n\nping?"),
                  ("c", "assistant", "pong")])
    assert [m.text for m in parse.replies_after_prompt(msgs, "[guard]\n\nping?", before_ids=set())] == ["pong"]


def test_no_reply_until_prompt_appears():
    msgs = _msgs([("a", "assistant", "old"), ("b", "assistant", "older")])
    assert parse.replies_after_prompt(msgs, "ping?", set()) == []
    assert parse.find_sent_prompt(msgs, "ping?", set()) is None


def test_find_sent_prompt_ignores_old_identical_message():
    msgs = _msgs([("a", "user", "ping?"), ("b", "assistant", "old"), ("c", "user", "ping?")])
    assert parse.find_sent_prompt(msgs, "ping?", before_ids={"a"}) == 2


def test_prompt_match_ignores_whitespace_changes():
    long_prompt = safety.wrap_prompt("Reply with just the word: pong", allow_actions=False)
    rendered = " ".join(long_prompt.split())  # the page may collapse newlines
    msgs = _msgs([("x", "user", rendered), ("y", "assistant", "pong")])
    assert parse.replies_after_prompt(msgs, long_prompt, set())[0].text == "pong"


def test_panel_looks_loaded():
    assert parse.panel_looks_loaded(PANEL)
    assert not parse.panel_looks_loaded("")
    assert not parse.panel_looks_loaded(None)
    assert not parse.panel_looks_loaded("Mumu")


# ----- reply_is_settled -----

def test_settled_needs_enough_polls():
    assert not parse.reply_is_settled(["a", "a"], stable_polls=3)


def test_settled_when_stable():
    assert parse.reply_is_settled(["", "x", "xy", "xy", "xy", "xy"], stable_polls=3)


def test_not_settled_while_growing():
    assert not parse.reply_is_settled(["x", "xy", "xyz", "xyz"], stable_polls=3)


def test_empty_reply_never_settled():
    assert not parse.reply_is_settled(["", "", "", ""], stable_polls=3)


def test_settled_rejects_bad_polls():
    with pytest.raises(ValueError):
        parse.reply_is_settled(["a"], stable_polls=0)


# ----- status panel -----

PANEL = """Mumu
Connected
13 scheduled tasks
ElevenLabs student plan cancellation reminder
Jan 28, 9:40 am
OpenAI Business Plan renewal reminder
Dec 17, 9:40 am
See all scheduled tasks
Today
Find distance to Richmond
Calculated 10.0 km straight distance
9:48 am
Update kanban board
11:24 am
Yesterday
Remove PS from image
Edited the photo
Cropped it
6:06 pm
"""


def test_parse_status_panel():
    r = parse.parse_status_panel(PANEL)
    assert r["agent"] == "Mumu" and r["state"] == "Connected"
    assert r["scheduled_count"] == 13
    assert r["scheduled"][0] == {"title": "ElevenLabs student plan cancellation reminder", "when": "Jan 28, 9:40 am"}
    assert len(r["scheduled"]) == 2
    assert r["scheduled_note"].startswith("Muse's panel shows the next 2 of 13")
    assert r["today"] == [
        {"title": "Find distance to Richmond", "detail": "Calculated 10.0 km straight distance",
         "time": "9:48 am", "day": "Today"},
        {"title": "Update kanban board", "detail": None, "time": "11:24 am", "day": "Today"},
        {"title": "Remove PS from image", "detail": "Edited the photo Cropped it", "time": "6:06 pm",
         "day": "Yesterday"},
    ]


def test_parse_status_panel_empty():
    r = parse.parse_status_panel(None)
    assert r["scheduled"] == [] and r["agent"] is None


def test_parse_status_panel_dangling_title():
    r = parse.parse_status_panel("Mumu\nConnected\nToday\nOnly a title")
    assert r["today"] == [{"title": "Only a title", "detail": None, "time": None, "day": "Today"}]


def test_day_header_formats():
    r = parse.parse_status_panel("Mumu\nConnected\nToday\nA\n9:00 am\nWed, Nov 25\nB\n10:00 pm")
    assert [(t["title"], t["day"]) for t in r["today"]] == [("A", "Today"), ("B", "Wed, Nov 25")]


# ----- spaces -----

def test_decode_space_testid():
    assert parse.decode_space_testid("hatch-nav-artifact-73706163653a746f646f2d636c65616e7570") == "todo-cleanup"
    assert parse.decode_space_testid("hatch-nav-chat") is None
    assert parse.decode_space_testid("hatch-nav-artifact-zz") is None


def test_parse_spaces_dedupes():
    tid = "hatch-nav-artifact-73706163653a746f646f2d636c65616e7570"
    out = parse.parse_spaces([{"testid": tid, "label": "Todo cleanup"}, {"testid": tid, "label": "dup"}])
    assert out == [{"slug": "todo-cleanup", "title": "Todo cleanup"}]


# ----- safety -----

def test_wrap_prompt_ask_only_by_default():
    out = safety.wrap_prompt("what's on today", allow_actions=False)
    assert out.startswith(safety.ASK_ONLY_PREFIX) and out.endswith("what's on today")


def test_wrap_prompt_with_actions_is_untouched():
    assert safety.wrap_prompt("  run r  ", allow_actions=True) == "run r"


def test_wrap_prompt_rejects_empty():
    with pytest.raises(ValueError):
        safety.wrap_prompt("   ", allow_actions=False)


def test_actions_need_flag_and_env(monkeypatch):
    monkeypatch.delenv(safety.ALLOW_ENV, raising=False)
    assert not safety.actions_allowed(True)
    monkeypatch.setenv(safety.ALLOW_ENV, "1")
    assert safety.actions_allowed(True)
    assert not safety.actions_allowed(False)


def test_selector_report_has_required_keys():
    rep = selector_report()
    for key in ("composer", "message_item", "status_panel", "side_chat_row"):
        assert key in rep["selectors"] and rep["selectors"][key] == SELECTORS[key]


# ----- CLI subprocess -----

def _resolve_cli(name):
    force = os.environ.get("CLI_ANYTHING_FORCE_INSTALLED", "").strip() == "1"
    path = shutil.which(name)
    if path:
        return [path]
    if force:
        raise RuntimeError(f"{name} not found in PATH. Install with: pip install -e .")
    return [sys.executable, "-m", "cli_anything.muse"]


class TestCLISubprocess:
    CLI = _resolve_cli("cli-anything-muse")

    def _run(self, args, env=None):
        e = dict(os.environ)
        e.update(env or {})
        return subprocess.run(self.CLI + args, capture_output=True, text=True, env=e)

    def test_help(self):
        r = self._run(["--help"])
        assert r.returncode == 0 and "chat" in r.stdout

    def test_selectors_json(self):
        r = self._run(["--json", "selectors"])
        assert r.returncode == 0
        assert json.loads(r.stdout)["url"] == "https://muse.ai/"

    def test_doctor_json(self, tmp_path):
        r = self._run(["--json", "--profile-dir", str(tmp_path / "p"), "doctor"])
        data = json.loads(r.stdout)
        assert data["profile_exists"] is False and "playwright_available" in data

    def test_allow_actions_locked_without_env(self):
        env = {safety.ALLOW_ENV: ""}
        r = self._run(["--json", "chat", "ask", "--allow-actions", "buy it"], env=env)
        assert r.returncode == 1
        assert json.loads(r.stdout)["type"] == "actions_locked"
