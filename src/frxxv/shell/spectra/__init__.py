"""Shell commands available in the spectra window."""

from math import isfinite

from frxxv.shell import boundary, frxx_links, mask, prod_nav, savefig
from frxxv.shell.moments import nav
from frxxv.shell.shell import replot_panels, with_arguments, with_name
from frxxv.shell.spectra import dealias, saved_bounds


def _navigate_angles(app_state, _interaction_manager, shell_output, command):
    name = command.name
    if len(command.args) > 1:
        shell_output.emit(f":{name} accepts at most one angle number", 1)
        return
    data = app_state.scan_data
    if data is None:
        shell_output.emit("No sweep is currently loaded", 1)
        return
    if name == "na" and not command.args:
        shell_output.emit(f"Angle number: {data.ray}", 0)
        return
    try:
        number = int(command.args[0]) if command.args else 1
    except ValueError:
        shell_output.emit(f":{name} angle number must be an integer", 1)
        return

    if name == "na":
        if not 0 <= number < data.ray_count:
            shell_output.emit(
                f"Angle number {number} is out of range for a sweep with {data.ray_count} angles",
                1,
            )
            return
        app_state.file_manager.step_radial(number - data.ray)
        return

    if number < 0:
        shell_output.emit(f":{name} angle count cannot be negative", 1)
        return
    delta = number if name == "+a" else -number
    if app_state.file_manager.step_radial(delta):
        boundary = "end" if delta > 0 else "beginning"
        shell_output.emit(f"Angle navigation halted at the {boundary} of the sweep", 1)


def _toggle_terrain(app_state, _interaction_manager, shell_output, command):
    if command.args:
        shell_output.emit("Usage: :terrain", 1)
        return
    app_state.use_topo = not getattr(app_state, "use_topo", False)
    app_state.main_window.panel_grid._update_all_panels()
    status = "on" if app_state.use_topo else "off"
    shell_output.emit(f"Terrain {status}", 0)


def _set_xlim(app_state, _interaction_manager, shell_output, *args):
    if len(args) == 1 and args[0].casefold() == "auto":
        limits = None
    else:
        try:
            left, right = map(float, args)
            if not (isfinite(left) and isfinite(right) and left < right):
                raise ValueError
        except ValueError:
            shell_output.emit(":xlim requires auto or two finite bounds with LEFT < RIGHT", 1)
            return
        limits = left, right
    app_state.spectra_xlim_override = limits
    app_state.main_window.panel_grid.sync_spectra_xlim()


COMMANDS = {
    "resolvemoments": with_arguments(frxx_links.resolve, "moments"),
    "+": with_arguments(nav.execute, 1),
    "-": with_arguments(nav.execute, -1),
    **dict.fromkeys(("+a", "-a", "na"), _navigate_angles),
    **dict.fromkeys(("begin", "end", "n", "ls"), with_name(nav.execute)),
    **dict.fromkeys(("lp", "p", "lock"), with_name(prod_nav.execute)),
    "bnd": with_arguments(boundary.execute),
    **dict.fromkeys(("u", "unfold"), dealias.unfold),
    **dict.fromkeys(("sda", "showdealias"), dealias.show_dealias),
    **dict.fromkeys(("savebounds", "sb"), saved_bounds.save),
    **dict.fromkeys(("listsavedbounds", "lsb"), saved_bounds.list_bounds),
    **dict.fromkeys(("plotsavedbounds", "psb"), saved_bounds.plot),
    "displaymask": with_arguments(mask.display_mask),
    "terrain": _toggle_terrain,
    "xlim": with_arguments(_set_xlim),
    "replot": replot_panels,
    "savefig": with_arguments(savefig.execute),
}
