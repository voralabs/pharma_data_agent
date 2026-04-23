"""Pharma commercial insights MVP CLI."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from rich.console import Console
from rich.panel import Panel

from runtime import (
    DEFAULT_DB_PATH,
    VISIBILITY_CHOICES,
    create_pharma_agent,
    looks_like_clarification,
    new_session_id,
    run_turn,
)

console = Console()


def main() -> None:
    parser = argparse.ArgumentParser(description="Pharma insights Deep Agent MVP (local SQLite).")
    parser.add_argument(
        "question",
        nargs="?",
        type=str,
        help="Business question to analyze (omit when using --interactive).",
    )
    parser.add_argument(
        "--interactive",
        action="store_true",
        help="Run in interactive multi-turn mode to trace full conversation.",
    )
    parser.add_argument(
        "--visibility",
        choices=VISIBILITY_CHOICES,
        default="standard",
        help="Terminal activity detail level.",
    )
    parser.add_argument(
        "--db-path",
        type=str,
        default=str(DEFAULT_DB_PATH),
        help="Path to SQLite database file.",
    )
    args = parser.parse_args()
    if not args.interactive and not args.question:
        parser.error("Provide a question or use --interactive mode.")

    db_path = Path(args.db_path).resolve()
    if not db_path.exists():
        console.print(
            Panel(
                f"Database not found at:\n{db_path}\n\nRun:\npython scripts/generate_dummy_data.py\npython scripts/build_sqlite.py",
                title="Missing Database",
                border_style="red",
            )
        )
        sys.exit(1)

    console.print("[dim]Creating agent...[/dim]")
    agent = create_pharma_agent(db_path=db_path)
    session_id = new_session_id()
    thread_id = f"pharma-session-{session_id}"
    project_name = os.getenv("LANGSMITH_PROJECT", "unset")
    tracing_enabled = os.getenv("LANGSMITH_TRACING", "").lower() == "true"

    console.print(f"[SESSION] id={session_id} thread={thread_id} visibility={args.visibility}")
    console.print(
        f"[TRACE] LangSmith project={project_name} tracing={'enabled' if tracing_enabled else 'disabled'}"
    )

    def handle_turn(question_text: str, turn_number: int) -> None:
        console.print(f"\n[TURN {turn_number}] User: {question_text}")

        def event_printer(event):
            if args.visibility != "quiet":
                console.print(event.line)

        result = run_turn(
            agent=agent,
            question=question_text,
            session_id=session_id,
            turn_number=turn_number,
            visibility=args.visibility,
            channel="local-terminal",
            event_callback=event_printer,
        )
        final_text = result.final_text.strip()
        if final_text:
            if looks_like_clarification(final_text):
                console.print(f"[CLARIFY] {final_text}")
                console.print("[WAITING] Enter 1/2/3:")
            else:
                console.print("[ANSWER]")
                console.print(final_text)
        else:
            console.print("[ANSWER]")
            console.print("(No final text returned.)")

    if args.interactive:
        console.print(
            "[dim]Interactive mode. Type your question. Use 'exit', 'quit', or Ctrl-D to stop.[/dim]\n"
        )
        turn_number = 1
        if args.question:
            try:
                handle_turn(args.question, turn_number)
                turn_number += 1
            except Exception as exc:  # noqa: BLE001
                console.print(Panel(f"[bold red]Error[/bold red]\n\n{exc}", border_style="red"))
                sys.exit(1)

        while True:
            try:
                user_input = input("You> ").strip()
            except EOFError:
                console.print("\n[dim]Session ended.[/dim]")
                break
            except KeyboardInterrupt:
                console.print("\n[dim]Session interrupted.[/dim]")
                break

            if not user_input:
                continue
            if user_input.lower() in {"exit", "quit"}:
                console.print("[dim]Session ended.[/dim]")
                break

            try:
                handle_turn(user_input, turn_number)
                turn_number += 1
            except Exception as exc:  # noqa: BLE001
                console.print(Panel(f"[bold red]Error[/bold red]\n\n{exc}", border_style="red"))
    else:
        console.print("[dim]Running analysis...[/dim]")
        try:
            handle_turn(args.question, turn_number=1)
        except Exception as exc:  # noqa: BLE001
            console.print(Panel(f"[bold red]Error[/bold red]\n\n{exc}", border_style="red"))
            sys.exit(1)


if __name__ == "__main__":
    main()
