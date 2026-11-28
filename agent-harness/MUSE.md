# Muse harness SOP

- **Backend:** muse.ai (Meta's Muse agent) has no public API, so the backend is the web page itself, driven by Playwright with a persistent browser profile (`~/.cli-anything-muse/profile`).
- **Data model:** chat messages are `[data-message-item]` elements inside `[role=log][aria-label="Chat messages"]`, with `data-message-id` and `data-message-role` (`user` | `assistant`). The right-hand status panel lists the agent's scheduled tasks and today's activity. Saved spaces show in the dock as `hatch-nav-artifact-<hex of "space:<slug>">`.
- **Completion:** Muse streams text and posts short progress notes, so a reply counts as done once the text of all new assistant messages has stayed the same for 3 polls, 2 s apart.
- **Safety:** ask-only by default (see `core/safety.py`). Actions need `--allow-actions` plus `MUSE_CLI_ALLOW_ACTIONS=1`.
- **Fragility:** every selector is in `core/selectors.py` and was mapped on 2026-11-28. Keep `tests/fake_muse.html` in step with it.
