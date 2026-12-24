"""Plot per-pulse azimuth and elevation from frxx IQ files."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from netCDF4 import Dataset
from matplotlib.backend_bases import MouseButton
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator, StrMethodFormatter


@dataclass(frozen=True)
class PulseAngles:
    first: int
    azimuth: np.ndarray
    elevation: np.ndarray
    path: Path

    @property
    def last(self) -> int:
        return self.first + self.azimuth.size - 1


def _read_angles(path: Path) -> tuple[np.ndarray, np.ndarray]:
    with Dataset(path) as dataset:
        if any(name not in dataset.variables or dataset[name].dimensions != ("time",)
               for name in ("azimuth", "elevation")):
            raise ValueError(f"{path}: expected azimuth and elevation on the time dimension")
        azimuth = np.ma.filled(dataset["azimuth"][:].astype("float32", copy=False), np.nan)
        elevation = np.ma.filled(dataset["elevation"][:].astype("float32", copy=False), np.nan)
    return azimuth, elevation


def load_pointing(files: list[Path]) -> list[PulseAngles]:
    blocks = []
    first = 0
    for path in files:
        azimuth, elevation = _read_angles(path)
        if azimuth.size:
            blocks.append(PulseAngles(first, azimuth, elevation, path))
            first += azimuth.size
    return blocks


def pointing_factory(panel_state, app_state, width_inches, height_inches, dpi, window, *, blocks):
    """Populate one panel with two pointing-angle axes sharing pulse numbers."""
    figure = Figure(figsize=(width_inches, height_inches), dpi=dpi, layout="constrained")
    azimuth_axis = figure.add_subplot()
    elevation_axis = azimuth_axis.twinx()
    azimuth_axis.set_xlabel("Pulse number")
    azimuth_axis.xaxis.set_major_locator(MaxNLocator(integer=True))
    azimuth_axis.xaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
    azimuth_axis.grid(axis="x", alpha=0.2)

    az_color = "tab:blue"
    el_color = "tab:orange"
    azimuth_axis.set_ylabel("Azimuth (°)", color=az_color)
    elevation_axis.set_ylabel("Elevation (°)", color=el_color)
    azimuth_axis.tick_params(axis="y", colors=az_color)
    elevation_axis.tick_params(axis="y", colors=el_color)
    azimuth_axis.set_ylim(-10, 370)
    elevation_axis.set_ylim(-10, 190)

    for block in blocks:
        pulses = np.arange(block.first, block.last + 1)
        marker = "." if block.first == block.last else None
        azimuth_axis.plot(pulses, block.azimuth, color=az_color, marker=marker, scalex=False)
        elevation_axis.plot(pulses, block.elevation, color=el_color, marker=marker, scalex=False)

    last_pulse = blocks[-1].last
    padding = max(5_000, round(last_pulse * 0.02))
    pulse_limits = (-padding, last_pulse + padding)
    azimuth_axis.set_xlim(panel_state.xlim or pulse_limits)
    panel_state.fig = figure
    panel_state.ax = azimuth_axis
    panel_state.xlim = azimuth_axis.get_xlim()
    panel_state.ylim = azimuth_axis.get_ylim()
    panel_state.connect_navigation = PulseNavigation(azimuth_axis, elevation_axis, pulse_limits).connect


class PulseNavigation:
    """Zoom and drag a shared pulse axis within its full extent."""

    def __init__(self, azimuth_axis, elevation_axis, pulse_limits):
        self.axis = azimuth_axis
        self.axes = (azimuth_axis, elevation_axis)
        self.pulse_limits = pulse_limits
        self._drag = None

    def connect(self, canvas) -> list[int]:
        callbacks = (
            ("scroll_event", self._zoom),
            ("button_press_event", self._start_pan),
            ("motion_notify_event", self._pan),
            ("button_release_event", self._end_pan),
        )
        return [canvas.mpl_connect(event, handler) for event, handler in callbacks]

    def _zoom(self, event):
        if event.inaxes not in self.axes or event.xdata is None or self._drag is not None:
            return
        left, right = self.axis.get_xlim()
        width = right - left
        first, last = self.pulse_limits
        new_width = min(last - first, max(1, width * 0.8 ** event.step))
        fraction = (event.xdata - left) / width
        self._move_view(event, event.xdata - new_width * fraction, new_width)

    def _start_pan(self, event):
        if event.button != MouseButton.LEFT:
            return
        self._drag = None
        if event.dblclick or event.inaxes not in self.axes:
            return
        left, right = self.axis.get_xlim()
        self._drag = (event.x, left, right - left)

    def _pan(self, event):
        if self._drag is None:
            return
        if event.buttons is not None and MouseButton.LEFT not in event.buttons:
            self._drag = None
            return
        start_x, left, width = self._drag
        delta = (start_x - event.x) * width / self.axis.bbox.width
        self._move_view(event, left + delta, width)

    def _end_pan(self, event):
        if event.button == MouseButton.LEFT:
            self._drag = None

    def _move_view(self, event, left, width):
        first, last = self.pulse_limits
        left = max(first, min(left, last - width))
        limits = (left, left + width)
        if limits != self.axis.get_xlim():
            self.axis.set_xlim(limits)
            event.canvas.draw_idle()
