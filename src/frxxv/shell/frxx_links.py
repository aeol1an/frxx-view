"""Find frxx files by recipe field or directory and open the linked window."""

from frxxv.ingest.case_types.frxx_case import FrxxTrack


def resolve(app_state, _interactions, output, kind, *args):
    if not isinstance(app_state.case, FrxxTrack):
        output.emit(f":resolve{kind} requires a frxx case", 1)
        return
    if len(args) != 1:
        output.emit(f"Usage: :resolve{kind} FIELD|DIRECTORY", 1)
        return
    source = app_state.case.current_file
    try:
        case = app_state.case.shared
        fields = getattr(app_state.scan_data, "products", None) or ()
        count = case.resolve(source, args[0], kind, fields=fields)
        if count:
            case.window_manager.open_window(kind, source=app_state)
    except (OSError, ValueError, KeyError) as error:
        output.emit(str(error), 1)
        return
    app_state.file_manager.sync_position()
    output.emit(f"Found {count} frxx {kind} files across {len(case.keys)} case positions", 0)
