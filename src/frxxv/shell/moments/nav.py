"""Built-in commands for non-wrapping moment navigation."""
from __future__ import annotations

from typing import Any


def execute(
    app_state,
    interaction_manager,
    shell_output: Any,
    action: int | str,
    *args: str,
):
    """Navigate by a sweep count, file number, or case boundary."""
    if action in ("begin", "end"):
        _go_to_boundary(app_state, shell_output, action, args)
        return
    if action == "n":
        _go_to_file(app_state, shell_output, args)
        return
    if action == "ls":
        _list_files(app_state, shell_output, args)
        return
    if action == "le":
        _list_edited_files(
            app_state,
            interaction_manager,
            shell_output,
            args,
        )
        return

    if len(args) > 1:
        shell_output.emit("Navigation accepts at most one sweep count", 1)
        return

    try:
        count = int(args[0]) if args else 1
    except ValueError:
        shell_output.emit("Navigation sweep count must be an integer", 1)
        return

    if count < 0:
        shell_output.emit("Navigation sweep count cannot be negative", 1)
        return

    case = app_state.case
    if not case.files:
        shell_output.emit("Navigation halted: the case has no files", 1)
        return

    direction = int(action)
    halted = app_state.file_manager.navigate(direction * count)
    if halted:
        boundary = "end" if direction > 0 else "beginning"
        shell_output.emit(
            f"Navigation halted at the {boundary} of the case",
            1,
        )


def _go_to_boundary(app_state, shell_output: Any, boundary: str, args):
    if args:
        shell_output.emit(f":{boundary} does not accept arguments", 1)
        return

    case = app_state.case
    if not case.files:
        shell_output.emit("Navigation halted: the case has no files", 1)
        return

    present = [index for index, path in enumerate(case.files) if path is not None]
    if not present:
        shell_output.emit("Navigation halted: no matching files", 1)
        return
    first = boundary == "begin"
    index = present[0] if first else present[-1]
    if case.current == index and case.data is not None:
        sweep = 0 if first else case.data.nsweeps - 1
        if case.data.sweep == sweep:
            return
    app_state.file_manager.load_file(index, last_sweep=not first)


def _go_to_file(app_state, shell_output: Any, args):
    if len(args) > 1:
        shell_output.emit(":n accepts at most one file number", 1)
        return

    case = app_state.case
    if not args:
        if not case.files:
            shell_output.emit("The case has no files", 1)
            return
        shell_output.emit(f"File number: {case.current}", 0)
        return

    try:
        file_number = int(args[0])
    except ValueError:
        shell_output.emit(":n file number must be an integer", 1)
        return

    if file_number < 0 or file_number >= len(case.files):
        shell_output.emit(
            f"File number {file_number} is out of range "
            f"for a case with {len(case.files)} files",
            1,
        )
        return

    app_state.file_manager.load_file(file_number)


def _list_files(app_state, shell_output: Any, args):
    if args:
        shell_output.emit(":ls does not accept arguments", 1)
        return

    case = app_state.case
    if not case.files:
        shell_output.emit("The case has no files", 1)
        return

    lines = ["Case files:"]
    for index, path in enumerate(case.files):
        marker = "*" if index == case.current else " "
        lines.append(f"{marker} {index}: {path.name if path is not None else '(no matching file)'}")
    shell_output.emit("\n".join(lines), 0)


def _list_edited_files(
    app_state,
    interaction_manager,
    shell_output: Any,
    args,
):
    if args:
        shell_output.emit(":le does not accept arguments", 1)
        return

    case = app_state.case
    if not case.files:
        shell_output.emit("The case has no files", 1)
        return

    edited_names = set(
        interaction_manager.window.edit_manager.edited_source_names()
    )
    matches = [
        (index, path)
        for index, path in enumerate(case.files)
        if path is not None and path.name in edited_names
    ]
    if not matches:
        shell_output.emit("No case files have active edits", 0)
        return

    lines = ["Edited case files:"]
    for index, path in matches:
        marker = "*" if index == case.current else " "
        lines.append(f"{marker} {index}: {path.name}")
    shell_output.emit("\n".join(lines), 0)
