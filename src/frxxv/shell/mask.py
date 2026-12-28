"""Toggle visualization of the combined interaction mask."""
from __future__ import annotations

from dataclasses import dataclass
from operator import gt, lt
from typing import Any

import numpy as np
from frxx import masks


@dataclass
class MaskSession:
    app_state: Any
    shell_output: Any
    manager: Any
    bits: int = masks.ALL_BITS
    scope: str = "window"

    def close(self, reason: str):
        self.manager.masks.disable_display()
        message = (
            "Mask display disabled after sweep change"
            if reason == "scan_changed"
            else "Mask display disabled"
        )
        self.shell_output.emit(message, 0)


def display_mask(app_state, interaction_manager, shell_output: Any, *args: str):
    """Toggle the combined mask display on every visible panel."""
    manager = interaction_manager
    bits = masks.ALL_BITS if not args else 0
    for name in args:
        flag = masks.FLAGS.get(name.upper())
        if flag is None:
            shell_output.emit(f"Unknown mask flag {name}. Available flags: {', '.join(masks.FLAGS)}", 1)
            return
        bits |= flag
    active = manager.get("mask")
    if active is not None and (not args or active.bits == bits):
        manager.stop("mask", reason="toggle")
        return

    if manager.masks.mask is None:
        shell_output.emit("No panel data available for mask display", 1)
        return

    if active is not None:
        active.bits = bits
        manager.masks.enable_display(bits)
        return

    session = MaskSession(app_state, shell_output, manager, bits=bits)
    manager.start("mask", session)
    manager.masks.enable_display(bits)
    shell_output.emit("Mask display enabled", 0)


_SNR_FLAGS = {"SNRH": masks.SNRH_THRESHOLD, "SNRV": masks.SNRV_THRESHOLD}
_COMPARISONS = {">": gt, "<": lt}


def mask_by_value(_app_state, interaction_manager, shell_output, *args):
    """Mask gates that match an SNR comparison on a native moment sweep."""
    controller = interaction_manager.masks
    if not controller.editable:
        shell_output.emit(":maskbyval requires a native frxx moment file", 1)
        return
    if len(args) != 3:
        shell_output.emit("Usage: :maskbyval SNRH|SNRV >|< VALUE", 1)
        return

    field, comparison, value = args
    flag = _SNR_FLAGS.get(field.upper())
    compare = _COMPARISONS.get(comparison)
    if flag is None or compare is None:
        shell_output.emit("Usage: :maskbyval SNRH|SNRV >|< VALUE", 1)
        return
    try:
        threshold = float(value)
    except ValueError:
        shell_output.emit("Mask threshold must be a floating-point number", 1)
        return

    resolved = interaction_manager.window.product_manager.resolve_raw(field)
    if resolved is None:
        shell_output.emit(f"SNR product {field!r} is unavailable", 1)
        return
    excluded = np.ma.filled(compare(np.ma.asarray(resolved[1]), threshold), False)
    controller.set_flag(flag, excluded)
