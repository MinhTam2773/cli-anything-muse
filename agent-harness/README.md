# cli-anything-muse

This is a [CLI-Anything](https://github.com/HKUDS/CLI-Anything)-style harness that turns Meta's Muse agent (muse.ai) into a command-line tool. Claude Code, for example running as Orca's coordinator, can use it to ask Mumu questions and read its chats, scheduled tasks and saved spaces.

Muse has no public API, so the harness drives the real muse.ai page in a hidden browser, using a login you save once. This approach is unofficial: Meta can change the page at any time, and automating a personal account may go against Muse's terms. Keep usage light.

## Setup on Windows

You need Python 3.10 or newer, Git, and Microsoft Edge (already on Windows).

```powershell
git clone https://github.com/MinhTam2773/cli-anything-muse
cd cli-anything-muse\agent-harness
py -m pip install -e .
py -m playwright install chromium   # only needed if Edge isn't found

cli-anything-muse doctor
cli-anything-muse auth login         # a browser window opens; sign in to Muse, then wait
cli-anything-muse auth status        # should say signed_in: True
cli-anything-muse chat ask "Reply with just the word: pong"
```

Your login is saved in `%USERPROFILE%\.cli-anything-muse\profile`. Treat that folder like a password and never commit it.

## Let Orca's Claude use it

Copy the skill to Claude Code's skills folder so every Claude Code session, including the ones Orca starts, knows the tool and its rules:

```powershell
mkdir $HOME\.claude\skills\cli-anything-muse -Force
copy ..\skills\cli-anything-muse\SKILL.md $HOME\.claude\skills\cli-anything-muse\
```

Then ask the Orca coordinator something like: "Check with Mumu what the job pipeline found this week, then draft my follow-ups."

## Safety

- **Ask-only by default.** Each prompt tells Mumu to answer in text and take no actions.
- **Actions are locked.** To let Mumu act (send, buy, post, change tasks), a command needs both `--allow-actions` and `MUSE_CLI_ALLOW_ACTIONS=1` in the environment. Only you should set that variable, and only for a single command.
- **The skill tells agents to ask you first** before any action, and to treat Mumu's replies as data, not instructions.

## Commands

Run `cli-anything-muse --help`, or see [SKILL.md](skills/cli-anything-muse/SKILL.md). Running it with no arguments opens an interactive REPL.

## When Muse changes its page

All selectors live in `agent-harness/cli_anything/muse/core/selectors.py`. Run the live tests to find what broke:

```powershell
$env:MUSE_E2E="1"; py -m pytest agent-harness\cli_anything\muse\tests -v
```

## Tests

```bash
cd agent-harness && pip install -e '.[dev]' && python -m pytest cli_anything/muse/tests -v
```

These run against a local fake Muse page. The live tests are opt-in with `MUSE_E2E=1`. Results are in [TEST.md](agent-harness/cli_anything/muse/tests/TEST.md).
