# Test plan and results: cli-anything-muse

## Part 1: Plan

### Inventory
- `test_core.py`: 25 unit and CLI subprocess tests. No browser, no network.
- `test_full_e2e.py`: 7 browser tests against `fake_muse.html`, plus 3 opt-in live tests against muse.ai.

### Unit tests (`test_core.py`)
- `parse.parse_messages` / `clean_text`: strips the "You:" prefix and Muse's action-row labels, skips unknown roles, handles `None`.
- `parse.new_assistant_messages`: only replies that appeared after our prompt.
- `parse.reply_is_settled`: waits through Muse's "working" notes and streaming. Never settles on empty text. Rejects bad input.
- `parse.parse_status_panel`: agent name, state, scheduled task count and list, today's activity, dangling titles.
- `parse.decode_space_testid` / `parse_spaces`: hex `space:<slug>` decoding, bad input, dedupe.
- `safety`: ask-only prefix by default, empty prompt rejected, actions need both `--allow-actions` and `MUSE_CLI_ALLOW_ACTIONS=1`.
- CLI subprocess: `--help`, `--json selectors`, `--json doctor`, and `--allow-actions` refused without the env var.

### E2E tests (`test_full_e2e.py`)
`fake_muse.html` copies the muse.ai markup the harness reads: composer textarea, `role=log` message list with `data-message-*` attributes, side chat rows, status panel and space dock entries. When a prompt is sent, it posts a "Checking now." note and then streams an answer word by word, the way Muse does.

### Workflows
- **Ask and wait.** This simulates Claude (via Orca) asking Mumu a question. Steps: open chat, record message ids, type the ask-only prompt, press Enter, then poll until the reply stops changing. It verifies that both assistant messages are captured in full, and that `complete` is true.
- **Timeout.** It verifies that a reply still streaming at the deadline returns `complete: false` with a note, and doesn't hang.
- **Side chat.** It verifies that switching to a named side chat reads that chat, and that an unknown name raises a clear error.
- **Panel reads.** It verifies the parsed results for tasks, spaces and side chats.
- **Installed CLI.** It runs `--json chat ask` end to end through the subprocess and verifies `mode: ask-only`.
- **Live (opt-in, `MUSE_E2E=1`).** It checks the saved login and the agent panel, then sends one ask-only "pong" round trip to the real Muse.

## Part 2: Results (2026-11-28, Linux, Python 3.13, Playwright Chromium 1243)

First full run: 29 passed, 2 failed, 3 skipped (live tests, no Muse login in the cloud sandbox).
Both failures were in the fixture: it lacked `white-space: pre-line`, so `innerText` collapsed newlines that the real Muse markup keeps. After fixing the fixture, the 2 tests were re-run alone:

```
test_full_e2e.py::TestFakeMuse::test_history PASSED
test_full_e2e.py::TestFakeMuse::test_tasks_spaces_side_chats PASSED
2 passed in 4.28s
```

Totals: 31 passed, 3 skipped (live).

### Coverage notes
- The live tests have not run yet. They need Tam's saved login on their own machine.
- If Muse changes its markup, the fake page will still pass while the live tests fail. When the live tests fail, update `core/selectors.py` and `fake_muse.html` together.

## Round 2: live smoke test fixes (2026-11-28)

The first live run on Tam's PC found two problems:
1. **`chat ask` returned old chat messages instead of the reply.** muse.ai renders the composer before chat history, so the "before" snapshot was empty and the old history counted as new. Fix: wait for history to stop loading before the snapshot, confirm our own message appeared, and take only the assistant messages after it (`parse.find_sent_prompt` / `replies_after_prompt`).
2. **`tasks` came back empty.** The agent panel renders empty and fills in later. Fix: poll until the panel text mentions scheduled tasks or Today, and return a note if it never does.

The fake page now loads history and the panel late, to reproduce both bugs. New tests: 5 unit tests and 2 browser regression tests. A new `debug` command counts matches for each selector over time, without reading any message content.

Full suite: 38 passed, 3 skipped (live).

## Round 3: live re-test (2026-11-28)

Live on Tam's PC: `auth status` saw 37 messages. `chat ask` returned exactly "pong" as 1 message. `tasks` showed count 14 with 3 titles, but the activity rows were paired out of step.
Fix: activity rows now end at a time line ("9:48 am") and carry their day header ("Yesterday"). `scheduled_note` explains that the panel lists only the next few tasks.
Re-ran test_core.py plus the tasks browser test: 31 passed.
