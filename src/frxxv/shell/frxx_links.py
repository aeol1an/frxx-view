"""Find the matching frxx file directory using the active file's recipe."""

from frxxv.ingest.case_types.frxx_case import FrxxTrack


def resolve(app_state, _interactions, output, kind, *args):
    if not isinstance(app_state.case, FrxxTrack):
        output.emit(f":resolve{kind} requires a frxx case", 1)
        return
    if len(args) != 1:
        output.emit(f"Usage: :resolve{kind} FIELD", 1)
        return
    source = app_state.case.current_file
    if source is None:
        output.emit("No file is open at this sweep", 1)
        return
    try:
        count = app_state.case.shared.resolve(source, args[0], kind)
    except (OSError, ValueError, KeyError) as error:
        output.emit(str(error), 1)
        return
    app_state.file_manager.sync_position()
    output.emit(f"Matched {count} of {len(app_state.case.files)} frxx {kind} files", 0)
