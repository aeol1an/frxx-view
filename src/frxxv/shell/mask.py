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
    field_callback: Any = None
    scope: str = "scan"

    def update(self, combined_mask):
        """Apply the current aggregate mask to every panel's data artist."""
        for panel_index in range(len(self.manager.window.state.panels)):
            self._apply_panel(panel_index, combined_mask)

    def reapply_panel(self, panel_index: int):
        """Reapply masking after a product change replaces a panel plot."""
        combined_mask = self.manager.masks.mask
        if combined_mask is not None:
            self._apply_panel(panel_index, combined_mask)

    def _apply_panel(self, panel_index: int, combined_mask):
        panel_state = self.manager.window.state.panels[panel_index]
        if panel_state.plot is None or panel_state.displayed_data is None:
            return

        data = panel_state.displayed_data
        # PPI plots show at most one rotation, while the mask covers the full sweep.
        hidden = masks.hidden(combined_mask[:data.shape[0]], self.bits)
        original_hidden = np.ma.getmaskarray(data)
        display_data = np.ma.array(
            np.ma.getdata(data),
            mask=np.logical_or(original_hidden, hidden),
            copy=True,
        )
        panel_state.plot.set_array(display_data)
        self._draw_panel(panel_index)

    def close(self, reason: str):
        try:
            self.manager.masks.changed.disconnect(self.update)
        except (RuntimeError, TypeError):
            pass
        try:
            self.manager.window.state.panel_field_changed.disconnect(
                self.field_callback
            )
        except (RuntimeError, TypeError):
            pass

        for panel_index, panel_state in enumerate(
            self.manager.window.state.panels
        ):
            if panel_state.plot is None or panel_state.displayed_data is None:
                continue
            panel_state.plot.set_array(panel_state.displayed_data)
            self._draw_panel(panel_index)

        message = (
            "Mask display disabled after sweep change"
            if reason == "scan_changed"
            else "Mask display disabled"
        )
        self.shell_output.emit(message, 0)

    def _draw_panel(self, panel_index: int):
        panel_frame = self.manager.window.panel_grid.panels[panel_index]
        if panel_frame.canvas is not None:
            panel_frame.canvas.draw_idle()


def display_mask(app_state, interaction_manager, shell_output: Any, *args: str):
    """Toggle the combined mask display on every panel."""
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

    combined_mask = manager.masks.mask
    if combined_mask is None:
        shell_output.emit("No panel data available for mask display", 1)
        return

    if active is not None:
        active.bits = bits
        active.update(combined_mask)
        return

    session = MaskSession(app_state, shell_output, manager, bits=bits)
    session.field_callback = session.reapply_panel
    manager.masks.changed.connect(session.update)
    manager.window.state.panel_field_changed.connect(session.field_callback)
    manager.start("mask", session)
    session.update(combined_mask)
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
