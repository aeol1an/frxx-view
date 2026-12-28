"""Shared exclusion flags for the current radar sweep."""

import numpy as np
from numpy.typing import NDArray
from PySide6.QtCore import QObject, Signal

from frxx import masks
from frxxv.config import LAYOUTS
from frxxv.controllers.edit_manager import MASK_PRODUCT


class MaskController(QObject):
    changed = Signal(object)

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self._mask: NDArray[np.uint64] | None = None
        self._source_mask: NDArray[np.uint64] | None = None
        self._last_lower: NDArray[np.uint32] | None = None
        self._boundary_active = False
        self.display_bits: int | None = None

    def _flags(self) -> NDArray[np.uint64] | None:
        if self._mask is None:
            state = self.window.state
            scan = state.scan_data
            source = getattr(scan, "mask_flags", None)
            data = state.panels[0].displayed_data
            if source is not None:
                self._mask = np.array(source, dtype=np.uint64, copy=True)
                self._source_mask = self._mask.copy()
            elif data is not None:
                if state.type == "spectra" and scan is not None:
                    shape = len(scan.rkm), len(scan.doppler)
                else:
                    shape = (len(scan.az), data.shape[1]) if state.type == "ppi" and scan is not None else data.shape
                self._mask = np.zeros(shape, dtype=np.uint64)
                self._source_mask = self._mask.copy()
            if self._mask is not None:
                self._boundary_active = bool(np.any(masks.hidden(self._mask, masks.OUTSIDE_BND)))
        return self._mask

    @property
    def editable(self) -> bool:
        return getattr(self.window.state.scan_data, "editable_mask", False)

    def _lower_edit(self) -> NDArray[np.uint32] | None:
        if not self.editable:
            return None
        return self.window.edit_manager.latest(MASK_PRODUCT)

    @property
    def mask(self) -> NDArray[np.uint64] | None:
        flags = self._flags()
        if flags is None:
            return None
        combined = flags.copy()
        lower = self._lower_edit()
        self._last_lower = lower
        if lower is not None:
            combined &= np.uint64(masks.FRXXV_BITS | masks.USER_BITS)
            combined |= lower
        return combined

    def has_unsaved_changes(self) -> bool:
        if self._mask is None or self._source_mask is None:
            return False
        current = self._mask.copy()
        if self._last_lower is not None and self._last_lower.shape == current.shape:
            current &= np.uint64(masks.FRXXV_BITS | masks.USER_BITS)
            current |= self._last_lower
        return not np.array_equal(current, self._source_mask)

    def refresh(self):
        """Publish the combined mask after an edit or viewer flag change."""
        flags = self.mask
        if flags is not None:
            if self.display_bits is not None:
                self.apply_visible(flags)
            self.changed.emit(flags)

    def _visible_panel_indices(self) -> range:
        state = self.window.state
        visible = len(LAYOUTS.get(state.layout, LAYOUTS["2x2"]))
        return range(min(visible, len(state.panels)))

    def _draw_panel(self, panel_index: int):
        panel_frame = self.window.panel_grid.panels[panel_index]
        if panel_frame.canvas is not None:
            panel_frame.canvas.draw_idle()

    def apply_panel(self, panel_index: int, combined_mask: NDArray[np.uint64] | None = None):
        """Apply the active display mask to one panel."""
        if self.display_bits is None:
            return
        panel_state = self.window.state.panels[panel_index]
        if panel_state.plot is None or panel_state.displayed_data is None:
            return
        if combined_mask is None:
            combined_mask = self.mask
        if combined_mask is None:
            return

        data = panel_state.displayed_data
        # PPI plots show at most one rotation, while the mask covers the full sweep.
        hidden = masks.hidden(combined_mask[:data.shape[0]], self.display_bits)
        if panel_state.spectra_velocity is not None and hidden.shape[1] != data.shape[1]:
            # Every unfolded velocity bin comes from the same column modulo the original FFT size.
            bins = panel_state.first_velocity_bin + np.arange(data.shape[1])
            hidden = hidden[:, bins % hidden.shape[1]]
        if hidden.shape != data.shape:
            return
        original_hidden = np.ma.getmaskarray(data)
        display_data = np.ma.array(
            np.ma.getdata(data),
            mask=np.logical_or(original_hidden, hidden),
            copy=True,
        )
        panel_state.plot.set_array(display_data)
        self._draw_panel(panel_index)

    def apply_visible(self, combined_mask: NDArray[np.uint64] | None = None):
        """Apply the active display mask to every currently visible panel."""
        if self.display_bits is None:
            return
        if combined_mask is None:
            combined_mask = self.mask
        if combined_mask is None:
            return
        for panel_index in self._visible_panel_indices():
            self.apply_panel(panel_index, combined_mask)
        self.window.panel_grid.sync_spectra_xlim()

    def enable_display(self, bits: int = masks.ALL_BITS):
        self.display_bits = bits
        self.apply_visible()

    def disable_display(self):
        self.display_bits = None
        for panel_index in self._visible_panel_indices():
            panel_state = self.window.state.panels[panel_index]
            if panel_state.plot is None or panel_state.displayed_data is None:
                continue
            panel_state.plot.set_array(panel_state.displayed_data)
            self._draw_panel(panel_index)
        self.window.panel_grid.sync_spectra_xlim()

    @property
    def boundary_selection(self) -> NDArray[np.bool_] | None:
        flags = self._flags()
        if flags is None or not self._boundary_active:
            return None
        return ~masks.hidden(flags, masks.OUTSIDE_BND)

    def set_flag(self, flag: int, excluded: NDArray[np.bool_] | None):
        """Replace one flag on this sweep. None clears it."""
        if not 0 < flag <= masks.ALL_BITS or flag & (flag - 1):
            raise ValueError("Expected one uint64 mask flag.")
        flags = self._flags()
        if flags is None:
            raise RuntimeError("Panel 0 has no data to define the mask shape.")
        if excluded is not None:
            excluded = np.asarray(excluded)
            if excluded.dtype.kind != "b" or excluded.shape != flags.shape:
                raise ValueError("Mask predicate must be boolean and match the sweep shape.")
        if flag & masks.FRXX_BITS:
            if not self.editable:
                raise ValueError("Editing frxx mask flags requires a native moment file")
            current = self._lower_edit()
            if current is None:
                current = flags.astype(np.uint32)
            replacement = current & np.uint32(masks.FRXX_BITS ^ flag)
            if excluded is not None:
                replacement[excluded] |= np.uint32(flag)
            if not np.array_equal(current, replacement):
                self.window.edit_manager.record_edit(MASK_PRODUCT, replacement)
                self.refresh()
            return

        flags &= np.uint64(masks.ALL_BITS ^ flag)
        if excluded is not None:
            flags[excluded] |= np.uint64(flag)
        if flag == masks.OUTSIDE_BND:
            self._boundary_active = excluded is not None
        self.refresh()

    def clear(self):
        """Forget interactive edits so the next sweep starts from its file flags."""
        self._mask = None
        self._source_mask = None
        self._last_lower = None
        self._boundary_active = False
