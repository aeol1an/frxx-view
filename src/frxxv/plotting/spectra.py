"""Range–Doppler panels for the currently selected spectra radial."""

import numpy as np

from frxx.viz.plotSpectra import plotRangeDoppler, updateRangeDopplerAxesText


class RangeWindow:
    def __init__(self, state):
        self.state = state
        self.ranges = np.array([])
        self.first = self.stop = 0

    def prepare(self, ranges):
        if np.array_equal(self.ranges, ranges):
            return
        self.ranges = ranges
        steps = np.diff(ranges)
        self.edges = (np.r_[ranges[0] - steps[0] / 2, ranges[:-1] + steps / 2, ranges[-1] + steps[-1] / 2]
                      if steps.size else np.array([ranges[0] - 0.5, ranges[0] + 0.5]))
        self.first, self.stop = 0, len(ranges)

    @property
    def limits(self):
        return self.edges[self.first], self.edges[self.stop]

    def _redraw(self):
        for panel in self.state.panels:
            if panel.ax is not None and panel.fig is not None:
                panel.ax.set_ylim(self.limits)
                panel.fig.canvas.draw_idle()

    def shift(self, direction):
        if not len(self.ranges):
            return
        width = self.stop - self.first
        self.first = max(0, min(self.first + direction, len(self.ranges) - width))
        self.stop = self.first + width
        self._redraw()

    def scroll(self, event):
        if event.inaxes is None or not event.step or not len(self.ranges):
            return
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
        self._redraw()

    def connect(self, canvas):
        return [canvas.mpl_connect("scroll_event", self.scroll)]


def _make_spectra_double_click_handler(panel_state, app_state):
    def handle_double_click(event):
        if not event.dblclick or event.inaxes is not panel_state.ax:
            return
        if event.xdata is None or event.ydata is None:
            return
        file = app_state.scan_data
        if file is None or panel_state.displayed_data is None:
            return

        rkm = np.asarray(file.rkm, dtype=np.float64)
        doppler = np.asarray(file.doppler, dtype=np.float64)
        if rkm.size == 0 or doppler.size == 0:
            return

        i_r = int(np.argmin(np.abs(rkm - event.ydata)))
        i_v = int(np.argmin(np.abs(doppler - event.xdata)))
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
            "event_x": float(event.xdata),
            "event_y": float(event.ydata),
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
    state.range_window.prepare(file.rkm)
    fig, ax, plot, cb = plotRangeDoppler(
        resolved.data, resolved.title, resolved.units, file.rkm, file.doppler,
        file.az[file.ray], file.el[file.ray], file.altitude, file.latitude, file.longitude,
        width=max(2, width_inches), aspectRatioWH=width_inches / height_inches,
        cmap=resolved.cmap, clims=(resolved.vmin, resolved.vmax, resolved.nticks),
        dpi=dpi, backend=False,
    )
    ax.set_ylim(state.range_window.limits)
    panel_state.fig, panel_state.ax, panel_state.plot, panel_state.cb = fig, ax, plot, cb
    panel_state.grid, panel_state.displayed_data = None, resolved.data
    panel_state.xlim, panel_state.ylim = ax.get_xlim(), ax.get_ylim()
    panel_state.updater = updateRangeDopplerAxesText
    panel_state.connect_navigation = state.range_window.connect
    panel_state.double_click_handler = _make_spectra_double_click_handler(panel_state, state)
