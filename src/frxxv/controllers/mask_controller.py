"""Shared exclusion flags for the current radar sweep."""

import numpy as np
from numpy.typing import NDArray
from PySide6.QtCore import QObject, Signal

from frxx import masks
from frxxv.controllers.edit_manager import MASK_PRODUCT


class MaskController(QObject):
    changed = Signal(object)

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self._mask: NDArray[np.uint64] | None = None
        self._boundary_active = False

    def _flags(self) -> NDArray[np.uint64] | None:
        if self._mask is None:
            state = self.window.state
            scan = state.scan_data
            source = getattr(scan, "mask_flags", None)
            data = state.panels[0].displayed_data
            if source is not None:
                self._mask = np.array(source, dtype=np.uint64, copy=True)
            elif data is not None:
                shape = (len(scan.az), data.shape[1]) if state.type == "ppi" and scan is not None else data.shape
                self._mask = np.zeros(shape, dtype=np.uint64)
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
        if lower is not None:
            combined &= np.uint64(masks.FRXXV_BITS | masks.USER_BITS)
            combined |= lower
        return combined

    def refresh(self):
        """Publish the combined mask after an edit or viewer flag change."""
        flags = self.mask
        if flags is not None:
            self.changed.emit(flags)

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
        self._boundary_active = False
