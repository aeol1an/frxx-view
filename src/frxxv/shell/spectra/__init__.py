"""Shell commands available in the spectra window."""

from frxxv.shell import frxx_links, mask, prod_nav
from frxxv.shell.moments import nav
from frxxv.shell.shell import with_arguments, with_name


COMMANDS = {
    "resolvemoments": with_arguments(frxx_links.resolve, "moments"),
    "+": with_arguments(nav.execute, 1),
    "-": with_arguments(nav.execute, -1),
    **dict.fromkeys(("begin", "end", "n", "ls"), with_name(nav.execute)),
    **dict.fromkeys(("lp", "p", "lock"), with_name(prod_nav.execute)),
    "displaymask": with_arguments(mask.display_mask),
}
