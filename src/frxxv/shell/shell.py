"""Parse and dispatch interactive shell commands."""
from __future__ import annotations

from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
import shlex
from typing import Any

from frxxv.shell import help


class CommandParseError(ValueError):
    """Raised when shell input cannot be parsed into a command."""


@dataclass(frozen=True)
class ParsedCommand:
    """A normalized shell command and its arguments."""

    name: str
    args: tuple[str, ...]
    text: str


class ShellParser:
    """Parse regular commands and commands whose arguments may be attached."""

    ATTACHED_ARGUMENT_COMMANDS = ("+", "-", "n")

    def parse(self, raw_command: str, available: Collection[str]) -> ParsedCommand:
        text = raw_command.strip()
        text = text.lstrip(":").strip()

        if not text:
            return ParsedCommand(name="", args=(), text="")

        name, *args = self._split(text)
        if name not in available:
            for prefix in self.ATTACHED_ARGUMENT_COMMANDS:
                if prefix not in available or not name.startswith(prefix):
                    continue
                value = name[len(prefix):]
                if not prefix.isalpha() or value.lstrip("+-").isdecimal():
                    return ParsedCommand(prefix, (value, *args), text)
        return ParsedCommand(name, tuple(args), text)

    @staticmethod
    def _split(text: str) -> tuple[str, ...]:
        if not text:
            return ()
        try:
            return tuple(shlex.split(text))
        except ValueError as error:
            raise CommandParseError(str(error)) from error


PARSER = ShellParser()
FRAME_ACTIONS = frozenset({"q", "widen", "shrink"})
FRAME_COMMANDS = FRAME_ACTIONS | {"help"}


def replot_panels(app_state, _interaction_manager, shell_output, command):
    if command.args:
        shell_output.emit(":replot does not accept arguments", 1)
        return
    app_state.main_window.panel_grid._update_all_panels()
CommandHandler = Callable[[Any, Any, Any, ParsedCommand], None]


def with_arguments(handler, *prefix_args) -> CommandHandler:
    """Adapt handlers that take only the command arguments."""
    def dispatch(state, interactions, output, command):
        handler(state, interactions, output, *prefix_args, *command.args)

    return dispatch


def with_name(handler) -> CommandHandler:
    """Adapt handlers that also take the command or alias that matched."""
    def dispatch(state, interactions, output, command):
        handler(state, interactions, output, command.name, *command.args)

    return dispatch


def execute(
    app_state,
    interaction_manager,
    shell_output: Any,
    raw_command: str,
    commands: Mapping[str, CommandHandler],
    data_window_type: str,
) -> ParsedCommand | None:
    """Parse and dispatch a command, returning commands owned by the window."""
    available = FRAME_COMMANDS.union(commands) & help.available_commands(data_window_type)
    try:
        command = PARSER.parse(raw_command, available)
    except CommandParseError as error:
        shell_output.emit(f"Could not parse command: {error}", 1)
        return None

    if command.name not in available:
        if command.name:
            shell_output.emit(f"Unknown command: {command.text}", 1)
    elif command.name in FRAME_ACTIONS:
        return command
    elif command.name == "help":
        help.execute(shell_output, *command.args, available=available, data_window_type=data_window_type)
    else:
        commands[command.name](app_state, interaction_manager, shell_output, command)
    return None
