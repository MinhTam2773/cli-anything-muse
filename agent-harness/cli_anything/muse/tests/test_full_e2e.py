"""End-to-end tests that drive a real browser.

Two layers:
1. TestFakeMuse runs the real Playwright backend and the installed CLI against
   fake_muse.html, a local page with muse.ai's markup. It needs Chromium but no
   Muse account, so it runs everywhere.
2. TestLiveMuse talks to the real muse.ai with your saved login. It is opt-in:
   set MUSE_E2E=1 after `cli-anything-muse auth login`. It only reads and asks a
   harmless ask-only question, and never uses --allow-actions.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from cli_anything.muse.core import browser, safety
from cli_anything.muse.tests.test_core import _resolve_cli

FAKE = (Path(__file__).parent / "fake_muse.html").resolve().as_uri()


@pytest.fixture
def fake_env(monkeypatch, tmp_path):
    monkeypatch.setenv("MUSE_CLI_URL", FAKE)
    exe = os.environ.get("MUSE_CLI_CHROMIUM_PATH")
    if exe:
        monkeypatch.setenv("MUSE_CLI_CHROMIUM_PATH", exe)
    return {"profile_dir": str(tmp_path / "profile")}


class TestFakeMuse:
    def test_history(self, fake_env):
        msgs = browser.history(limit=5, **fake_env)
        assert msgs == [
            {"id": "m1", "role": "user", "text": "hello"},
            {"id": "m2", "role": "assistant", "text": "Hi Tam."},
        ]

    def test_ask_waits_for_streamed_reply(self, fake_env):
        prompt = safety.wrap_prompt("what is the answer", allow_actions=False)
        r = browser.ask(prompt, timeout_s=30, poll_s=0.5, stable_polls=3, **fake_env)
        print(f"\n  reply: {r['reply']!r}")
        assert r["complete"] is True
        assert r["reply"] == "Checking now.\n\nThe answer is 42."
        assert [m["role"] for m in r["messages"]] == ["assistant", "assistant"]

    def test_ask_ignores_late_loading_history(self, fake_env):
        # Regression: on the live page, history loads after the composer, and the
        # first version returned the old chat as the "reply".
        r = browser.ask("ping", timeout_s=30, poll_s=0.5, stable_polls=3, **fake_env)
        texts = [m["text"] for m in r["messages"]]
        assert "Hi Tam." not in texts and r["reply"].endswith("42.")

    def test_status_counts_history(self, fake_env):
        assert browser.status(**fake_env)["messages_visible"] == 2

    def test_ask_times_out_cleanly(self, fake_env):
        r = browser.ask("hi", timeout_s=1, poll_s=0.5, stable_polls=5, **fake_env)
        assert r["complete"] is False and "note" in r

    def test_side_chat_switch(self, fake_env):
        msgs = browser.history(side_chat="Routine", **fake_env)
        assert msgs[-1]["text"] == "Routine side chat"

    def test_unknown_side_chat(self, fake_env):
        with pytest.raises(ValueError):
            browser.history(side_chat="Nope", **fake_env)

    def test_tasks_spaces_side_chats(self, fake_env):
        t = browser.tasks(**fake_env)
        assert t["scheduled_count"] == 2 and t["today"][0]["title"] == "Find distance to Richmond"
        assert {s["slug"] for s in browser.spaces(**fake_env)} == {"todo-cleanup", "daily-brief-2026-11-18"}
        rows = browser.side_chats(**fake_env)
        assert rows[0] == {"title": "News", "unread": True}

    def test_cli_ask_json(self, fake_env):
        env = dict(os.environ, MUSE_CLI_URL=FAKE)
        cmd = _resolve_cli("cli-anything-muse") + [
            "--json", "--profile-dir", fake_env["profile_dir"], "chat", "ask", "--timeout", "40", "what", "is", "it"]
        r = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=90)
        assert r.returncode == 0, r.stderr
        data = json.loads(r.stdout)
        assert data["mode"] == "ask-only" and data["reply"].endswith("42.")


@pytest.mark.skipif(os.environ.get("MUSE_E2E") != "1", reason="live Muse test: set MUSE_E2E=1 after auth login")
class TestLiveMuse:
    def test_signed_in(self):
        assert browser.status()["signed_in"] is True

    def test_tasks_has_agent(self):
        assert browser.tasks()["agent"]

    def test_ask_only_roundtrip(self):
        prompt = safety.wrap_prompt("Reply with just the word: pong", allow_actions=False)
        r = browser.ask(prompt, timeout_s=120)
        print(f"\n  live reply: {r['reply'][:200]!r}")
        assert r["complete"] and "pong" in r["reply"].lower()
