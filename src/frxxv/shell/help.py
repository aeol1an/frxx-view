"""Display concise help for interactive shell commands."""
from __future__ import annotations

from collections.abc import Collection
from typing import Any


COMMANDS = {
    "Command shell": {
        "data_window_type": "all",
        "cmds": (
            (
                ":help",
                "list available commands",
                'Usage:\n'
                '  :help [COMMAND]\n'
                '\n'
                'Lists all commands when COMMAND is omitted. If COMMAND is '
                'provided, shows detailed help for that command.',
            ),
            (
                ":q",
                "close the command shell",
                'Usage:\n'
                '  :q\n'
                '\n'
                'Closes the command shell without closing the data window.',
            ),
            (
                ":widen",
                "make the command shell wider",
                'Usage:\n'
                '  :widen\n'
                '\n'
                'Widens the command shell by one step.',
            ),
            (
                ":shrink",
                "make the command shell narrower",
                'Usage:\n'
                '  :shrink\n'
                '\n'
                'Narrows the command shell by one step.',
            ),
        ),
    },
    "IQ sweep markers": {
        "data_window_type": "qc",
        "cmds": (
            (
                ":newsweep", "mark the start of a sweep",
                "Double-click the first pulse of a new sweep. A new start "
                "also closes any open sweep on the preceding pulse. A "
                "boundary cannot split a bad-pulse range. Repeat "
                ":newsweep to turn off the mode.",
            ),
            (
                ":endsweep", "mark the end of a sweep",
                "Double-click the last pulse to include in each active sweep. "
                "A boundary cannot split a bad-pulse range. Repeat :endsweep "
                "to turn off the mode.",
            ),
            (
                ":newvol", "toggle a new volume at a sweep start",
                "Double-click a green sweep start to mark it blue as the first "
                "sweep of a volume. Double-click a blue marker to restore it "
                "to green. Repeat :newvol to turn off the mode.",
            ),
            (
                ":write", "export the QC plan and close the window",
                "The final sweep needs an explicit :endsweep marker. Returns "
                "the QC plan JSON to frxx to write one header-only frxx IQ "
                "file per marked sweep. Red ranges are cut out before the "
                "remaining pulses are joined.",
            ),
            (
                ":bad", "mark a bad-pulse range",
                "Double-click both endpoints of one range in the same sweep. "
                "Writing cuts both endpoints and all pulses between them. "
                "Run :bad again to mark another range.",
            ),
            (
                ":taz", "start sweeps at azimuth crossings",
                "Usage: :taz AZIMUTH\n"
                "Enter an angle in degrees. A sweep starts on the later pulse "
                "of each crossing in either direction.",
            ),
            (
                ":fb", "mark the original file boundaries",
                "Add a sweep start on each file's first pulse and a sweep end "
                "on its last pulse.",
            ),
            (
                ":fbanchor", "toggle snapping to the original file boundaries",
                "While enabled, :newsweep snaps to the nearest file start and "
                ":endsweep snaps to the nearest file end. The setting stays on "
                "when you switch modes. Repeat :fbanchor to turn it off.",
            ),
            (
                ":del", "remove the nearest marker",
                "Double-click near a marker to remove that line. A bad-pulse "
                "range needs both of its red markers. A sweep end needs a "
                "preceding start. Repeat :del to turn off the mode.",
            ),
        ),
    },
    "Linked moments": {
        "data_window_type": "spectra",
        "cmds": (
            (":resolvemoments", "find matching frxx moment files",
             "Usage: :resolvemoments FIELD|DIRECTORY\n"
             "Open moments using a field's recipe or a directory relative to the working directory."),
            (":terrain", "toggle terrain-adjusted beam height (AGL vs ARL)",
             "Usage: :terrain\n"
             "Toggle terrain elevation lookups for the right-hand beam height axis."),
        ),
    },
    "Linked spectra": {
        "data_window_type": "moments",
        "cmds": ((":resolvespectra", "find matching frxx spectra files",
                  "Usage: :resolvespectra FIELD|DIRECTORY\n"
                  "Open spectra using a field's recipe or a directory relative to the working directory."),),
    },
    "Spectra display": {
        "data_window_type": "spectra",
        "cmds": (
            (":xlim", "set or reset the shared Doppler velocity limits",
             "Usage: :xlim LEFT RIGHT or :xlim auto\n"
             "Set fixed velocity limits in m/s across all spectra panels. "
             "Use auto to restore the automatic limits for the active view. "
             "With :sda active, auto uses ±120% of Nyquist."),
        ),
    },
    "Saved spectra bounds": {
        "data_window_type": "spectra",
        "cmds": (
            (":savebounds, :sb", "save the current spectra view by name",
             "Usage: :sb NAME\nSave the current file, sweep, ray, and visible range gates."),
            (":listsavedbounds, :lsb", "list saved spectra views",
             "Usage: :lsb\nList each name, ray angle, and range bounds."),
            (":plotsavedbounds, :psb", "restore a saved spectra view",
             "Usage: :psb NAME\nLoad the saved sweep and ray and restore the visible range."),
        ),
    },
    "Angle navigation": {
        "data_window_type": "spectra",
        "cmds": (
            (":+a", "move forward by angles in the current sweep",
             "Usage: :+a [COUNT]\n"
             "Moves forward without wrapping. COUNT defaults to 1 and must be nonnegative. "
             "The space before COUNT may be omitted."),
            (":-a", "move backward by angles in the current sweep",
             "Usage: :-a [COUNT]\n"
             "Moves backward without wrapping. COUNT defaults to 1 and must be nonnegative. "
             "The space before COUNT may be omitted."),
            (":na", "show or select the angle number in the current sweep",
             "Usage: :na [NUMBER]\n"
             "Shows the current angle number or selects the zero-based ray index NUMBER. "
             "The space before NUMBER may be omitted."),
        ),
    },
    "Navigation": {
        "data_window_type": ("moments", "spectra"),
        "cmds": (
            (
                ":replot",
                "replot all panels",
                'Usage:\n'
                '  :replot\n'
                '\n'
                'Rebuilds every panel from scratch (for example, to refresh terrain heights after zooming).',
            ),
            (
                ":+",
                "move forward by sweeps",
                'Usage:\n'
                '  :+ [NUMSWEEPS]\n'
                '\n'
                'Moves forward by NUMSWEEPS without wrapping past the end of '
                'the case. NUMSWEEPS is an optional nonnegative integer that '
                'defaults to 1. The space before NUMSWEEPS may be omitted.',
            ),
            (
                ":-",
                "move backward by sweeps",
                'Usage:\n'
                '  :- [NUMSWEEPS]\n'
                '\n'
                'Moves backward by NUMSWEEPS without wrapping past the start '
                'of the case. NUMSWEEPS is an optional nonnegative integer '
                'that defaults to 1. The space before NUMSWEEPS may be '
                'omitted.',
            ),
            (
                ":n",
                "show or select the case file number",
                'Usage:\n'
                '  :n [FILENUM]\n'
                '\n'
                'Shows the current file number when FILENUM is omitted, or '
                'loads zero-based file number FILENUM when provided. The '
                'space before FILENUM may be omitted.',
            ),
            (
                ":begin",
                "go to the first sweep in the case",
                'Usage:\n'
                '  :begin\n'
                '\n'
                'Loads the first file and first sweep in the case.',
            ),
            (
                ":end",
                "go to the last sweep in the case",
                'Usage:\n'
                '  :end\n'
                '\n'
                'Loads the last file and last sweep in the case.',
            ),
            (
                ":ls",
                "list case files",
                'Usage:\n'
                '  :ls\n'
                '\n'
                'Lists every file in the case with its zero-based file '
                'number. An asterisk marks the current file.',
            ),
            (
                ":le",
                "list case files with active edits",
                'Usage:\n'
                '  :le\n'
                '\n'
                'Lists case files that have active edit histories. An '
                'asterisk marks the current file.',
            ),
        ),
    },
    "Products": {
        "data_window_type": ("moments", "spectra"),
        "cmds": (
            (
                ":lp",
                "list products in the current file",
                'Usage:\n'
                '  :lp\n'
                '\n'
                'Lists the FIELD names available in the current file, '
                'including fields created through active edits.',
            ),
            (
                ":lock",
                "lock the selected panel to its current raw field",
                'Usage:\n'
                '  :lock\n'
                '\n'
                'Changes the selected panel from a configured search product '
                'to its currently resolved FIELD. The panel then remains on '
                'that field instead of following configured priorities.',
            ),
            (
                ":p",
                "set the selected panel's product",
                'Usage:\n'
                '  :p SEARCH_PROD\n'
                '  :p FIELD SHORTHAND CMAP\n'
                '  :p FIELD SHORTHAND CMAP VMIN VMAX\n'
                '  :p FIELD SHORTHAND CMAP VMIN VMAX NTICKS\n'
                '  :p FIELD SHORTHAND CMAP VMIN VMAX NTICKS UNITS\n'
                '\n'
                'SEARCH_PROD selects the first available field using its '
                'priority order in the product configuration. FIELD is the '
                'product name in the file itself, and SHORTHAND is the plot '
                'title. Custom VMIN and VMAX may both be empty strings to '
                'calculate fixed limits from the current data. NTICKS '
                'defaults to 5. With one optional trailing '
                'argument, an integer is NTICKS; any other value is UNITS. '
                'Fields not present in the current data require explicit '
                'VMIN and VMAX.',
            ),
        ),
    },
    "Doppler information": {
        "data_window_type": "moments",
        "cmds": (
            (
                ":prf",
                "show pulse repetition frequency",
                'Usage:\n'
                '  :prf\n'
                '\n'
                'Prints the unique pulse repetition frequencies for the '
                'current sweep in hertz.',
            ),
            (
                ":prt",
                "show pulse repetition time",
                'Usage:\n'
                '  :prt\n'
                '\n'
                'Prints the unique pulse repetition times for the current '
                'sweep in seconds.',
            ),
            (
                ":pw, :pulsewidth",
                "show pulse width",
                'Usage:\n'
                '  :pw\n'
                '  :pulsewidth\n'
                '\n'
                'Prints the unique pulse widths for the current sweep in '
                'microseconds. The two commands are aliases.',
            ),
            (
                ":ra, :maxrange",
                "show unambiguous range",
                'Usage:\n'
                '  :ra\n'
                '  :maxrange\n'
                '\n'
                'Prints the unique unambiguous ranges for the current sweep '
                'in kilometers. The two commands are aliases.',
            ),
            (
                ":wl, :wavelength",
                "show radar wavelength",
                'Usage:\n'
                '  :wl\n'
                '  :wavelength\n'
                '\n'
                'Prints the unique radar wavelengths for the current sweep '
                'in meters. The two commands are aliases.',
            ),
            (
                ":va, :nyquist",
                "show Nyquist velocity",
                'Usage:\n'
                '  :va\n'
                '  :nyquist\n'
                '\n'
                'Prints the unique Nyquist velocities for the current sweep '
                'in meters per second. The two commands are aliases.',
            ),
        ),
    },
    "Double-click tools": {
        "data_window_type": "moments",
        "cmds": (
            (
                ":vals",
                "toggle moment-value output and click marker",
                'Usage:\n'
                '  :vals\n'
                '\n'
                'Enables or disables printing gate and moment values when a '
                'panel is double-clicked. The selected gate is marked on all '
                'panels.',
            ),
            (
                ":center",
                "toggle plot centering",
                'Usage:\n'
                '  :center\n'
                '\n'
                'Enables or disables recentering the plots on a '
                'double-clicked gate while preserving the current zoom.',
            ),
            (
                ":coords",
                "toggle latitude/longitude output",
                'Usage:\n'
                '  :coords\n'
                '\n'
                'Enables or disables printing the latitude and longitude of '
                'a double-clicked gate.',
            ),
            (
                ":raytime",
                "toggle ray-time output",
                'Usage:\n'
                '  :raytime\n'
                '\n'
                'Enables or disables printing the timestamp of the ray '
                'containing a double-clicked gate.',
            ),
        ),
    },
    "Product editing": {
        "data_window_type": "moments",
        "cmds": (
            (
                ":copy",
                "copy a product in the current sweep",
                'Usage:\n'
                '  :copy SOURCE_FIELD DEST_FIELD\n'
                '\n'
                'Copies SOURCE_FIELD to a new DEST_FIELD in the current '
                'sweep. Both arguments are required, and FIELD names refer to '
                'products in the file itself.',
            ),
            (
                ":copyall",
                "copy a product across all sweeps in file",
                'Usage:\n'
                '  :copyall SOURCE_FIELD DEST_FIELD\n'
                '\n'
                'Copies SOURCE_FIELD to a new DEST_FIELD in every sweep of '
                'the current file. Both arguments are required, and FIELD '
                'names refer to products in the file itself.',
            ),
            (
                ":del",
                "delete a product in the current sweep",
                'Usage:\n'
                '  :del FIELD\n'
                '\n'
                'Marks FIELD for deletion in the current sweep. FIELD is the '
                'product name in the file itself.',
            ),
            (
                ":delall",
                "delete a product across all sweeps in file",
                'Usage:\n'
                '  :delall FIELD\n'
                '\n'
                'Marks FIELD for deletion in every sweep of the current file. '
                'FIELD is the product name in the file itself.',
            ),
        ),
    },
    "Value editing": {
        "data_window_type": "moments",
        "cmds": (
            (
                ":set",
                "set selected gates in the selected product",
                'Usage:\n'
                '  :set VALUE\n'
                '\n'
                'Sets every gate in the current selection mask to the '
                'floating-point VALUE in the selected panel\'s field. VALUE '
                'is required.',
            ),
        ),
    },
    "Edit history": {
        "data_window_type": "moments",
        "cmds": (
            (
                ":edits",
                "list edits in the current sweep",
                'Usage:\n'
                '  :edits\n'
                '\n'
                'Lists each edited FIELD and its history in the current '
                'sweep. An asterisk marks the active history state.',
            ),
            (
                ":sedits, :sweepedits",
                "list edits in the current sweep",
                'Usage:\n'
                '  :sedits\n'
                '  :sweepedits\n'
                '\n'
                'Lists each edited FIELD and its history in the current '
                'sweep. An asterisk marks the active history state. The two '
                'commands are aliases of :edits.',
            ),
            (
                ":pedits",
                "list a product's edits across all sweeps in file",
                'Usage:\n'
                '  :pedits [FIELD]\n'
                '\n'
                'Lists the edit history for FIELD in every sweep of the '
                'current file. FIELD is optional and defaults to the selected '
                'panel\'s field.',
            ),
            (
                ":undo",
                "undo one current-sweep product edit",
                'Usage:\n'
                '  :undo [FIELD]\n'
                '\n'
                'Moves FIELD back one edit in the current sweep. FIELD is '
                'optional and defaults to the selected panel\'s field.',
            ),
            (
                ":undoall",
                "undo one product edit across all sweeps",
                'Usage:\n'
                '  :undoall [FIELD]\n'
                '\n'
                'Moves FIELD back one edit in every sweep of the current '
                'file. FIELD is optional and defaults to the selected panel\'s '
                'field.',
            ),
            (
                ":redo",
                "redo one current-sweep product edit",
                'Usage:\n'
                '  :redo [FIELD]\n'
                '\n'
                'Moves FIELD forward one edit in the current sweep. FIELD is '
                'optional and defaults to the selected panel\'s field.',
            ),
            (
                ":redoall",
                "redo one product edit across all sweeps in file",
                'Usage:\n'
                '  :redoall [FIELD]\n'
                '\n'
                'Moves FIELD forward one edit in every sweep of the current '
                'file. FIELD is optional and defaults to the selected panel\'s '
                'field.',
            ),
            (
                ":rmedits",
                "remove a product's current-sweep edit history",
                'Usage:\n'
                '  :rmedits FIELD\n'
                '\n'
                'Removes the entire edit history for FIELD from the current '
                'sweep. FIELD is required.',
            ),
        ),
    },
    "Selections": {
        "data_window_type": ("moments", "spectra"),
        "cmds": (
            (
                ":bnd",
                "toggle interactive boundary drawing",
                'Usage:\n'
                '  :bnd\n'
                '\n'
                'Enables or disables boundary selection. Double-click to add '
                'boundary points, then Shift+double-click after at least '
                'three points to close the boundary and update the selection '
                'mask.',
            ),
            (
                ":displaymask",
                "toggle which mask flags hide data",
                'Usage:\n'
                '  :displaymask [FLAG ...]\n'
                '\n'
                'With no flags, toggles display masking using all flags. '
                'Give names such as SNRH_THRESHOLD, SNRV_THRESHOLD, or '
                'OUTSIDE_BND to show only those exclusions. This changes only '
                'the display.',
            ),
        ),
    },
    "Spectral Dealiasing": {
        "data_window_type": "spectra",
        "cmds": (
            (":u, :unfold", "set the fold count inside the current boundary",
             "Usage: :u FOLD or :unfold FOLD\n"
             "Sets FRXXSDA on the current ray inside the :bnd selection. Positive folds "
             "shift toward higher velocities, negative folds shift toward lower velocities, "
             "and zero clears the correction."),
            (":sda, :showdealias", "toggle spectral dealias contours",
             "Usage: :sda or :showdealias\n"
             "Shows or hides FRXXSDA contours for the current ray on all spectra panels."),
        ),
    },
    "Moment Value Editing": {
        "data_window_type": "moments",
        "cmds": (
            (
                ":maskbyval",
                "change an SNR mask flag on the current frxx moment sweep",
                'Usage:\n'
                '  :maskbyval SNRH|SNRV >|< VALUE\n'
                '\n'
                'Replaces the chosen field\'s mask flag with the gates that '
                'match the comparison. Gates equal to VALUE are excluded by '
                'neither comparison. Use :undo mask and :redo mask to step '
                'through mask edits.',
            ),
            (
                ":fu, :forced_unfolding",
                "force-unfold selected velocities",
                'Usage:\n'
                '  :fu FOLD_COUNT\n'
                '  :forced_unfolding FOLD_COUNT\n'
                '\n'
                'Force-unfolds selected gates in the selected panel\'s '
                'velocity field into the interval centered on integer '
                'FOLD_COUNT times the Nyquist velocity. FOLD_COUNT is '
                'required. The two commands are aliases.',
            ),
        ),
    },
    "Figure export": {
        "data_window_type": "moments",
        "cmds": (
            (
                ":savefig",
                "save visible panels as a PNG",
                'Usage:\n'
                '  :savefig [NAME [AZIMUTH_INTERVAL [RANGE_INTERVAL]]]\n'
                '\n'
                'Saves the visible panels as a 300 DPI PNG in the configured '
                'output image directory. Omit NAME or pass None to use the '
                'current file name. The azimuth and range intervals default '
                'to 60 degrees and 3 km. Pass None for an interval to disable '
                'its grid. Example: :savefig None 45 5',
            ),
        ),
    },
    "Spectra figure export": {
        "data_window_type": "spectra",
        "cmds": (
            (
                ":savefig",
                "save visible panels as a PNG",
                'Usage:\n'
                '  :savefig [NAME]\n'
                '\n'
                'Saves the visible spectra panels as a 300 DPI PNG in the '
                'configured output image directory. Omit NAME or pass None '
                'to use the current file name.',
            ),
        ),
    },
    "File output": {
        "data_window_type": "moments",
        "cmds": (
            (
                ":w, :write",
                "write the edited current file",
                'Usage:\n'
                '  :w\n'
                '  :write\n'
                '\n'
                'Writes the current file with active edits to the configured '
                'output directory. It refuses to replace an existing output '
                'file. The two commands are aliases.',
            ),
            (
                ":w!, :overwrite",
                "overwrite the current file with its edits",
                'Usage:\n'
                '  :w!\n'
                '  :overwrite\n'
                '\n'
                'Overwrites the source file with active edits, clears that '
                'file\'s edit history, and reloads the current sweep. The file '
                'format must support overwriting. The two commands are '
                'aliases.',
            ),
            (
                ":ws, :writesweeps",
                "write one edited file per sweep",
                'Usage:\n'
                '  :ws\n'
                '  :writesweeps\n'
                '\n'
                'Writes the current file with active edits as one output file '
                'per sweep in the configured output directory. It refuses to '
                'replace an existing output target. The two commands are '
                'aliases.',
            ),
        ),
    },
}


def _command_names(label: str) -> tuple[str, ...]:
    return tuple(alias.strip().removeprefix(":").casefold() for alias in label.split(","))


def available_commands(data_window_type: str) -> set[str]:
    """Return the documented command names and aliases for a window type."""
    return {
        name
        for _, section in _sections(data_window_type)
        for label, *_ in section["cmds"]
        for name in _command_names(label)
    }


def _sections(data_window_type: str | None):
    for title, section in COMMANDS.items():
        kinds = section["data_window_type"]
        if isinstance(kinds, str):
            kinds = (kinds,)
        if data_window_type is None or "all" in kinds or data_window_type in kinds:
            yield title, section


def detailed_help(requested: str, data_window_type: str | None = None) -> str | None:
    """Return detailed help for a command when it has been documented."""
    requested = requested.removeprefix(":").casefold()
    for _, section in _sections(data_window_type):
        for command in section["cmds"]:
            if requested in _command_names(command[0]):
                return command[2] if len(command) == 3 else None
    return None


def execute(shell_output: Any, *args: str, available: Collection[str], data_window_type: str):
    """List the commands understood by the interactive shell."""
    if args:
        if len(args) > 1:
            shell_output.emit(":help accepts at most one command", 1)
            return
        requested = args[0].removeprefix(":").casefold()
        command_help = detailed_help(requested, data_window_type) if requested in available else None
        if command_help is None:
            shell_output.emit(f"No help found for :{requested}", 1)
            return
        shell_output.emit(command_help, 0)
        return

    lines = ["Available commands:"]
    for title, section in _sections(data_window_type):
        entries = []
        for label, description, *_details in section["cmds"]:
            names = [name for name in _command_names(label) if name in available]
            if names:
                aliases = ", ".join(f":{name}" for name in names)
                entries.extend((f"  {aliases}", f"    {description}"))
        if entries:
            lines.extend(("", f"{title}:", *entries))
    lines.extend(
        (
            "",
            "Use :help COMMAND for detailed help.",
        )
    )
    shell_output.emit("\n".join(lines), 0)
