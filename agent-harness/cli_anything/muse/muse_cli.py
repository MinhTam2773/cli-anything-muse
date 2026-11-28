#!/usr/bin/env python3
"""cli-anything-muse: talk to Meta's Muse agent (muse.ai) from the command line.

Muse has no public API. This harness drives the real muse.ai page in a
browser with your saved login, so agents such as Claude Code (for example
through Orca) can ask Mumu questions and read its tasks.
"""

from __future__ import annotations

import json
import shlex
from typing import Any

import click

from cli_anything.muse import __version__
from cli_anything.muse.core import browser, safety
from cli_anything.muse.core.selectors import selector_report

_json_output = False
_opts: dict[str, Any] = {"profile_dir": None, "browser_channel": None}


def emit(data: Any, message: str | None = None) -> None:
    if _json_output:
        click.echo(json.dumps(data, ensure_ascii=False, indent=2, default=str))
        return
    if message:
        click.echo(message)
    if isinstance(data, dict):
        for k, v in data.items():
            if isinstance(v, (list, dict)):
                click.echo(f"{k}:")
                click.echo(json.dumps(v, ensure_ascii=False, indent=2, default=str))
            else:
                click.echo(f"{k}: {v}")
    elif isinstance(data, list):
        for item in data:
            click.echo(json.dumps(item, ensure_ascii=False, default=str) if isinstance(item, dict) else f"- {item}")
    elif data is not None:
        click.echo(str(data))


def fail(message: str, error_type: str = "runtime_error") -> None:
    if _json_output:
        click.echo(json.dumps({"error": message, "type": error_type}, ensure_ascii=False))
    else:
        click.echo(f"Error: {message}", err=True)
    raise SystemExit(1)


def _run(fn, *args, **kwargs):
    try:
        return fn(*args, profile_dir=_opts["profile_dir"], browser_channel=_opts["browser_channel"], **kwargs)
    except browser.NotSignedIn as exc:
        fail(str(exc), "not_signed_in")
    except ValueError as exc:
        fail(str(exc), "invalid_input")
    except RuntimeError as exc:
        fail(str(exc))


@click.group(invoke_without_command=True)
@click.option("--json", "json_flag", is_flag=True, help="Machine-readable JSON output.")
@click.option("--profile-dir", type=click.Path(), default=None, help="Browser profile holding the Muse login.")
@click.option("--browser-channel", default=None, help="msedge, chrome, or omit for auto.")
@click.version_option(__version__, prog_name="cli-anything-muse")
@click.pass_context
def cli(ctx, json_flag, profile_dir, browser_channel):
    """Ask Muse (Mumu) questions and read its chats, tasks and spaces."""
    global _json_output
    _json_output = json_flag
    _opts["profile_dir"] = profile_dir
    _opts["browser_channel"] = browser_channel
    if ctx.invoked_subcommand is None:
        ctx.invoke(repl)


@cli.command()
def doctor():
    """Check Playwright and the saved login profile."""
    emit(browser.doctor(_opts["profile_dir"]))


@cli.command()
def selectors():
    """Show the DOM selectors this harness depends on."""
    emit(selector_report())


@cli.command()
@click.option("--wait", "wait_s", default=8.0, show_default=True, help="Seconds to sample.")
def debug(wait_s):
    """Count matches for each selector over time (no message content). Use when a command returns nothing."""
    emit(_run(browser.debug_counts, wait_s=wait_s))


# ----- auth -----

@cli.group()
def auth():
    """Sign in to Muse and check the saved login."""


@auth.command("login")
@click.option("--wait-seconds", default=300, show_default=True, help="How long to wait for you to sign in.")
def auth_login(wait_seconds):
    """Open a visible browser on muse.ai. Sign in there; the login is saved for later commands."""
    emit(_run(browser.login, wait_seconds=wait_seconds))


@auth.command("status")
def auth_status():
    """Check whether the saved login still opens the Muse chat."""
    emit(_run(browser.status))


# ----- chat -----

@cli.group()
def chat():
    """Ask Mumu and read chat history."""


@chat.command("ask")
@click.argument("prompt", nargs=-1, required=True)
@click.option("--side-chat", default=None, help="Send in a side chat instead of the main chat.")
@click.option("--timeout", "timeout_s", default=180, show_default=True, help="Seconds to wait for the full reply.")
@click.option("--allow-actions", is_flag=True,
              help=f"Let Mumu take actions. Also needs {safety.ALLOW_ENV}=1 set by the person.")
def chat_ask(prompt, side_chat, timeout_s, allow_actions):
    """Send PROMPT to Mumu and print its reply. Ask-only by default."""
    if allow_actions and not safety.actions_allowed(True):
        fail(f"--allow-actions also needs {safety.ALLOW_ENV}=1 in the environment, set by the person.",
             "actions_locked")
    allowed = safety.actions_allowed(allow_actions)
    try:
        text = safety.wrap_prompt(" ".join(prompt), allowed)
    except ValueError as exc:
        fail(str(exc), "invalid_input")
    result = _run(browser.ask, text, side_chat=side_chat, timeout_s=timeout_s)
    result["mode"] = "actions" if allowed else "ask-only"
    if _json_output:
        emit(result)
    else:
        click.echo(result["reply"] or "(no reply)")
        if not result.get("complete"):
            click.echo(f"\n[{result.get('note')}]", err=True)


@chat.command("history")
@click.option("-n", "--limit", default=10, show_default=True, help="How many recent messages.")
@click.option("--side-chat", default=None, help="Read a side chat instead of the main chat.")
def chat_history(limit, side_chat):
    """Print the most recent messages."""
    msgs = _run(browser.history, limit=limit, side_chat=side_chat)
    if _json_output:
        emit(msgs)
    else:
        for m in msgs:
            who = "You" if m["role"] == "user" else "Mumu"
            click.echo(f"--- {who} ---\n{m['text']}\n")


@chat.command("latest")
@click.option("--side-chat", default=None)
def chat_latest(side_chat):
    """Print Mumu's latest reply."""
    msgs = [m for m in _run(browser.history, limit=50, side_chat=side_chat) if m["role"] == "assistant"]
    emit(msgs[-1] if msgs else {"note": "no assistant messages visible"})


@cli.command("side-chats")
def side_chats_cmd():
    """List side chats."""
    emit(_run(browser.side_chats))


@cli.command("tasks")
def tasks_cmd():
    """List scheduled tasks and today's activity from the agent panel."""
    emit(_run(browser.tasks))


@cli.command("spaces")
def spaces_cmd():
    """List saved spaces (Muse's artifacts, like daily briefs)."""
    emit(_run(browser.spaces))


# ----- repl -----

@cli.command()
def repl():
    """Interactive mode. Type a command without the program name, e.g. `chat ask hi`."""
    from cli_anything.muse.utils.repl_skin import ReplSkin

    skin = ReplSkin("muse", version=__version__)
    skin.print_banner()
    session = skin.create_prompt_session()
    commands = {
        "chat ask <text>": "Ask Mumu (ask-only)",
        "chat history [-n N]": "Recent messages",
        "chat latest": "Mumu's latest reply",
        "side-chats": "List side chats",
        "tasks": "Scheduled tasks and today's activity",
        "spaces": "Saved spaces",
        "auth status": "Check login",
        "help / quit": "",
    }
    while True:
        try:
            line = skin.get_input(session, project_name="mumu")
        except (EOFError, KeyboardInterrupt):
            break
        line = (line or "").strip()
        if not line:
            continue
        if line in ("quit", "exit", "q"):
            break
        if line == "help":
            skin.help(commands)
            continue
        try:
            cli.main(args=shlex.split(line), standalone_mode=False)
        except SystemExit:
            pass
        except click.ClickException as exc:
            skin.error(exc.format_message())
    skin.print_goodbye()


def main():
    cli()


if __name__ == "__main__":
    main()
