"""Shell commands available in the spectra window."""

from frxxv.shell import frxx_links, mask, prod_nav
from frxxv.shell.moments import nav
from frxxv.shell.shell import replot_panels, with_arguments, with_name


def _toggle_terrain(app_state, _interaction_manager, shell_output, command):
    if command.args:
        shell_output.emit("Usage: :terrain", 1)
        return
    app_state.use_topo = not getattr(app_state, "use_topo", False)
    app_state.main_window.panel_grid._update_all_panels()
    status = "on" if app_state.use_topo else "off"
    shell_output.emit(f"Terrain {status}", 0)


COMMANDS = {
    "resolvemoments": with_arguments(frxx_links.resolve, "moments"),
    "+": with_arguments(nav.execute, 1),
    "-": with_arguments(nav.execute, -1),
    **dict.fromkeys(("begin", "end", "n", "ls"), with_name(nav.execute)),
    **dict.fromkeys(("lp", "p", "lock"), with_name(prod_nav.execute)),
    "displaymask": with_arguments(mask.display_mask),
    "terrain": _toggle_terrain,
    "replot": replot_panels,
}
