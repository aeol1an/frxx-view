"""Range–Doppler panels for the currently selected spectra radial."""

import math
import numpy as np
from matplotlib.backend_bases import MouseButton
from PySide6.QtCore import QObject, Signal

from frxx.viz.plotSpectra import plotRangeDoppler, setRangeDopplerXlim, updateRangeDopplerAxesText
from frxxv.plotting.spectral_dealias import occupied_bins, read_folds, unfold_spectra


def _velocity_limits(state, nyquist):
    if state.spectra_xlim_override is not None:
        return state.spectra_xlim_override
    if not nyquist:
        return None
    edge = nyquist * 1.2 if state.show_spectra_dealias else nyquist
    return -edge, edge


class RangeWindow(QObject):
    limits_changed = Signal()

    def __init__(self, state):
        super().__init__()
        self.state = state
        self.ranges = np.array([])
        self.edges = np.array([])
        self.first = self.stop = 0
        self.low = self.high = 0.0
        self._drag = None

    def prepare(self, ranges):
        if np.array_equal(self.ranges, ranges):
            return
        self.ranges = ranges
        steps = np.diff(ranges)
        self.edges = (np.r_[ranges[0] - steps[0] / 2, ranges[:-1] + steps / 2, ranges[-1] + steps[-1] / 2]
                      if steps.size else np.array([ranges[0] - 0.5, ranges[0] + 0.5]))
        self.first, self.stop = 0, len(ranges)
        self.low, self.high = float(self.edges[0]), float(self.edges[-1])
        self._drag = None

    @property
    def limits(self):
        return self.low, self.high

    def gate_bounds(self):
        """Return the inclusive gate indices nearest the visible range edges."""
        first = int(np.argmin(np.abs(self.edges[:-1] - self.low)))
        last = int(np.argmin(np.abs(self.edges[1:] - self.high)))
        return first, max(first, last)

    def set_gate_bounds(self, first, last):
        if not 0 <= first <= last < len(self.ranges):
            raise ValueError("Saved range gates are outside the current ray")
        previous_limits = self.limits
        self.first, self.stop = first, last + 1
        self._drag = None
        self._sync_limits_from_grid()
        self._redraw(previous_limits)

    def _is_plot_axes(self, axes) -> bool:
        if axes is None:
            return False
        for panel in self.state.panels:
            if panel.cb is not None and axes is panel.cb.ax:
                return False
            if panel.ax is not None and (
                axes is panel.ax or axes in panel.ax.get_shared_x_axes().get_siblings(panel.ax)
            ):
                return True
        return False

    def _fractional_low(self) -> float:
        return float(np.interp(self.low, self.edges, np.arange(len(self.edges), dtype=np.float64)))

    def _is_grid_aligned(self) -> bool:
        tol = 1e-9 * max(1.0, abs(float(self.edges[-1] - self.edges[0])))
        return (
            abs(self.low - float(self.edges[self.first])) <= tol
            and abs(self.high - float(self.edges[self.stop])) <= tol
        )

    def _sync_limits_from_grid(self):
        self.low = float(self.edges[self.first])
        self.high = float(self.edges[self.stop])

    def _snap_to_nearest(self):
        if self._is_grid_aligned():
            return
        n = len(self.ranges)
        width = max(1, min(n, self.stop - self.first))
        first = max(0, min(int(round(self._fractional_low())), n - width))
        self.first, self.stop = first, first + width
        self._sync_limits_from_grid()

    def _redraw(self, previous_limits):
        if self.limits == previous_limits:
            return
        for panel in self.state.panels:
            if panel.ax is not None and panel.fig is not None:
                panel.ax.set_ylim(self.limits)
                panel.fig.canvas.draw_idle()
        self.limits_changed.emit()

    def shift(self, direction):
        if not len(self.ranges):
            return
        previous_limits = self.limits
        n = len(self.ranges)
        width = self.stop - self.first
        if not self._is_grid_aligned():
            f_low = self._fractional_low()
            first = math.ceil(f_low) if direction > 0 else math.floor(f_low)
        else:
            first = self.first + direction
        self.first = max(0, min(first, n - width))
        self.stop = self.first + width
        self._sync_limits_from_grid()
        self._redraw(previous_limits)

    def scroll(self, event):
        if not self._is_plot_axes(event.inaxes) or not event.step or not len(self.ranges) or self._drag is not None:
            return
        previous_limits = self.limits
        self._snap_to_nearest()
        n = len(self.ranges)
        for _ in range(min(n, max(1, int(abs(event.step))))):
            width = self.stop - self.first
            trimmed = n - width
            if event.step > 0 and width > 1:
                if trimmed % 2 == 0:
                    self.stop -= 1
                else:
                    self.first += 1
            elif event.step < 0 and trimmed:
                if self.stop < n and (trimmed % 2 or self.first == 0):
                    self.stop += 1
                else:
                    self.first -= 1
        self._sync_limits_from_grid()
        self._redraw(previous_limits)

    def _start_pan(self, event):
        if event.button != MouseButton.LEFT:
            return
        self._drag = None
        if event.dblclick or not self._is_plot_axes(event.inaxes) or not len(self.ranges):
            return
        self._drag = (event.y, self.low, self.high - self.low, event.inaxes)

    def _pan(self, event):
        if self._drag is None:
            return
        if event.buttons is not None and MouseButton.LEFT not in event.buttons:
            self._drag = None
            return
        start_y, low, span, axes = self._drag
        height = axes.bbox.height
        if height <= 0:
            return
        delta = (start_y - event.y) * span / height
        first_edge, last_edge = float(self.edges[0]), float(self.edges[-1])
        new_low = max(first_edge, min(low + delta, last_edge - span))
        new_high = new_low + span
        previous_limits = self.limits
        self.low, self.high = new_low, new_high
        self._redraw(previous_limits)

    def _end_pan(self, event):
        if event.button == MouseButton.LEFT:
            self._drag = None

    def connect_canvas(self, canvas):
        callbacks = (
            ("scroll_event", self.scroll),
            ("button_press_event", self._start_pan),
            ("motion_notify_event", self._pan),
            ("button_release_event", self._end_pan),
        )
        return [canvas.mpl_connect(event, handler) for event, handler in callbacks]


def _make_spectra_double_click_handler(panel_state, app_state):
    def handle_double_click(event):
        ax = panel_state.ax
        if not event.dblclick or event.inaxes not in ax.get_shared_x_axes().get_siblings(ax):
            return
        if event.inaxes is ax:
            x, y = event.xdata, event.ydata
        else:
            # The overlaid beam-height axis receives clicks over the spectra.
            x, y = ax.transData.inverted().transform((event.x, event.y))
        if x is None or y is None:
            return
        file = app_state.scan_data
        if file is None or panel_state.displayed_data is None:
            return

        rkm = np.asarray(file.rkm, dtype=np.float64)
        doppler = panel_state.spectra_velocity
        if rkm.size == 0 or doppler.size == 0:
            return

        i_r = int(np.argmin(np.abs(rkm - y)))
        i_v = int(np.argmin(np.abs(doppler - x)))
        x_center = float(doppler[i_v])
        y_center = float(rkm[i_r])

        neighbor_distances = []
        if i_v > 0:
            neighbor_distances.append(abs(x_center - float(doppler[i_v - 1])))
        if i_v + 1 < doppler.size:
            neighbor_distances.append(abs(x_center - float(doppler[i_v + 1])))
        if i_r > 0:
            neighbor_distances.append(abs(y_center - float(rkm[i_r - 1])))
        if i_r + 1 < rkm.size:
            neighbor_distances.append(abs(y_center - float(rkm[i_r + 1])))
        gatewidth = float(min(neighbor_distances)) if neighbor_distances else 0.0

        modifiers = tuple(
            sorted(
                str(value).lower()
                for value in (getattr(event, "modifiers", ()) or ())
            )
        )
        try:
            button = int(event.button)
        except (TypeError, ValueError):
            button = event.button

        panel_index = app_state.panels.index(panel_state)
        payload = {
            "panel_number": panel_index,
            "event_x": float(x),
            "event_y": float(y),
            "i_r": i_r,
            "i_v": i_v,
            "r_center": y_center,
            "v_center": x_center,
            "x_center": x_center,
            "y_center": y_center,
            "value": panel_state.displayed_data[i_r, i_v],
            "gatewidth": gatewidth,
            "button": button,
            "key": event.key,
            "modifiers": modifiers,
        }
        app_state.panel_double_clicked.emit(payload)

    return handle_double_click


def spectra_factory(panel_state, state, width_inches, height_inches, dpi, window):
    file = state.scan_data
    if file is None:
        return
    resolved = (window.product_manager.resolve(panel_state.product) if panel_state.product
                else window.product_manager.no_product())
    if resolved is None:
        return
    ranges, velocity = file.rkm, file.doppler
    nyquist = abs(float(file.va[file.ray]))
    state.range_window.prepare(ranges)
    plotted, centers, first = resolved.data, velocity, 0
    grid = None
    if not state.show_spectra_dealias:
        try:
            folds = read_folds(window, (len(ranges), len(velocity)))
        except ValueError as error:
            window.shell_output.emit(str(error), 1)
        else:
            plotted, centers, first = unfold_spectra(plotted, velocity, nyquist, folds)
            if np.any(folds) and nyquist > 0:
                # Keep selection coordinates in source-bin order for :bnd and :u.
                grid = velocity + 2 * nyquist * folds, np.broadcast_to(ranges[:, None], folds.shape)
    fig, ax, plot, cb = plotRangeDoppler(
        plotted, resolved.title, resolved.units, ranges, centers,
        file.az[file.ray], file.el[file.ray], file.altitude, file.latitude, file.longitude,
        width=max(2, width_inches), aspectRatioWH=width_inches / height_inches,
        cmap=resolved.cmap, clims=(resolved.vmin, resolved.vmax, resolved.nticks),
        dpi=dpi, backend=False, useTopo=getattr(state, "use_topo", False),
        ylim=state.range_window.limits,
        xlim=_velocity_limits(state, nyquist),
    )
    panel_state.fig, panel_state.ax, panel_state.plot, panel_state.cb = fig, ax, plot, cb
    panel_state.grid, panel_state.displayed_data = grid, plotted
    panel_state.spectra_velocity, panel_state.first_velocity_bin = centers, first
    panel_state.xlim, panel_state.ylim = ax.get_xlim(), ax.get_ylim()
    panel_state.updater = updateRangeDopplerAxesText
    panel_state.connect_navigation = state.range_window.connect_canvas
    panel_state.double_click_handler = _make_spectra_double_click_handler(panel_state, state)


def sync_spectra_xlim(state, panels):
    """Share a velocity range spanning the Nyquist interval and visible data."""
    file = state.scan_data
    if file is None:
        return
    nyquist = abs(float(file.va[file.ray]))
    limits = _velocity_limits(state, nyquist)
    if limits is None:
        return
    left, right = limits
    if state.spectra_xlim_override is None and not state.show_spectra_dealias:
        n_bins = len(file.doppler)
        half_bin = nyquist / n_bins
        for panel in panels:
            centers = panel.spectra_velocity
            if centers is None or panel.plot is None or len(centers) == n_bins:
                continue
            occupied = np.flatnonzero(occupied_bins(panel.plot.get_array()).any(axis=0))
            if not occupied.size:
                continue
            first = panel.first_velocity_bin
            if first + occupied[0] < 0:
                left = min(left, float(centers[occupied[0]]) - half_bin)
            if first + occupied[-1] >= n_bins:
                right = max(right, float(centers[occupied[-1]]) + half_bin)

    for panel in panels:
        if panel.ax is not None:
            before = panel.ax.get_xlim()
            setRangeDopplerXlim(panel.ax, (left, right))
            if panel.ax.get_xlim() != before:
                panel.fig.canvas.draw_idle()
