"""Show the visible part of the selected spectra ray on linked PPI panels."""

import math

import numpy as np

from frxx.viz.polar import ground_arc_distances


class SpectraOverlay:
    def __init__(self, moments, spectra, signals):
        self.moments = moments
        self.signals = signals
        self.view = spectra.spectra_view
        self.overlay = None
        self.moments.scan_changed.connect(self._refresh)
        self.signals.spectra_view_changed.connect(self._set_view)
        self._refresh()

    def disconnect(self):
        self.moments.scan_changed.disconnect(self._refresh)
        self.signals.spectra_view_changed.disconnect(self._set_view)
        self._remove()

    def _set_view(self, view):
        self.view = view
        self._refresh()

    def _refresh(self):
        data = self.moments.scan_data
        view = self.view
        if (
            self.moments.type != "ppi" or data is None or view is None
            or self.moments.case.shared.keys[self.moments.case.current] != view.file_key
            or data.sweep_number != view.sweep_number
        ):
            self._remove()
            return

        azimuth = math.radians(view.azimuth)
        ranges = ground_arc_distances(np.maximum(view.range_limits, 0), data.fixedAngle)
        x = ranges * math.sin(azimuth)
        y = ranges * math.cos(azimuth)
        plots = self.moments.plot_controller
        if self.overlay is None:
            self.overlay = plots.plot(x, y, color="tab:pink", linewidth=1, marker="o", markersize=3)
        else:
            plots.update(self.overlay, x=x, y=y)

    def _remove(self):
        if self.overlay is not None:
            self.moments.plot_controller.remove(self.overlay)
            self.overlay = None
