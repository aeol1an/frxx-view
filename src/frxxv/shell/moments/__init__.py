"""Command catalog for the radar moments window."""

from frxxv.shell import basic_edits, boundary, doppler, frxx_links, mask, prod_nav
from frxxv.shell.moments import dealias, nav, savefig, vals, write
from frxxv.shell.shell import replot_panels, with_arguments, with_name


COMMANDS = {
    # Sweep and file navigation
    "resolvespectra": with_arguments(frxx_links.resolve, "spectra"),
    "+": with_arguments(nav.execute, 1),
    "-": with_arguments(nav.execute, -1),
    **dict.fromkeys(("begin", "end", "n", "ls", "le"), with_name(nav.execute)),

    # Field selection, measurements, and overlays
    **dict.fromkeys(("lp", "p", "lock"), with_name(prod_nav.execute)),
    **dict.fromkeys(doppler.COMMANDS, with_name(doppler.execute)),
    "bnd": with_arguments(boundary.execute),
    "displaymask": with_arguments(mask.display_mask),
    "replot": replot_panels,
    "vals": with_arguments(vals.execute),
    "coords": with_arguments(vals.execute_coords),
    "raytime": with_arguments(vals.execute_raytime),
    "center": with_arguments(vals.execute_center),

    # Product and value editing
    "maskbyval": with_arguments(mask.mask_by_value),
    **dict.fromkeys((
        "copy", "copyall", "set", "del", "delall",
        "undo", "undoall", "redo", "redoall",
        "edits", "sedits", "sweepedits", "pedits", "rmedits",
    ), with_name(basic_edits.execute)),
    **dict.fromkeys(dealias.COMMANDS, with_name(dealias.execute)),

    # Export
    "savefig": with_arguments(savefig.execute),
    **dict.fromkeys(write.COMMANDS, with_name(write.execute)),
}
