"""
Individual panel: a rounded-border frame hosting a FigureCanvasQTAgg.

Responsibilities:
  • selection highlight (right-click)
  • debounced axes relim on resize (no full replot)
  • canvas lifecycle (swap on field change)
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, QEvent
from PySide6.QtWidgets import QFrame, QVBoxLayout
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.backends.backend_qt import NavigationToolbar2QT
from matplotlib.backend_tools import Cursors
import numpy as np

from typing import Callable, Optional

PlotFactory   = Callable[..., None]
UpdateFactory = Callable[..., bool]

from frxxv.config import (
    BORDER_COLOR_SELECTED,
    BORDER_COLOR_UNSELECTED,
    BORDER_WIDTH_PX,
    BORDER_RADIUS_PX,
    MIN_PANEL_WIDTH_INCHES,
    MIN_PANEL_HEIGHT_INCHES,
    RESIZE_DEBOUNCE_MS,
    USER_CONFIG,
)
from frxxv.state import WindowState
from frxxv.controllers.panel_lims_controller import PanelLimsController

class PanelFrame(QFrame):
    def __init__(self, index: int, state: WindowState, lims: PanelLimsController, parent=None):
        super().__init__(parent)
        self.index = index
        self.appstate = state
        self.state = state.panels[index]
        self.lims = lims
        self.canvas: FigureCanvasQTAgg | None = None
        self.toolbar: NavigationToolbar2QT | None = None
        self._mouse_callbacks: list[int] = []
        self._axes = None
        self._axes_callbacks: list[int] = []

        # Object name for scoped stylesheet selector
        self._obj_name = f"panel_{index}"
        self.setObjectName(self._obj_name)

        # Inner layout — margins keep the rounded border corners visible
        self._inner_layout = QVBoxLayout(self)
        margin = BORDER_WIDTH_PX + 1
        self._inner_layout.setContentsMargins(margin, margin, margin, margin)
        self._inner_layout.setSpacing(0)

        # Minimum size derived from config (in pixels at configured DPI)
        self.device_pixel_ratio = USER_CONFIG.user_config["device_pixel_ratio"]
        self.dpi_x = max(
            self.logicalDpiX() * self.device_pixel_ratio,
            72,
        )
        self.dpi_y = max(
            self.logicalDpiY() * self.device_pixel_ratio,
            72,
        )
        self.setMinimumSize(
            int(MIN_PANEL_WIDTH_INCHES * self.dpi_x),
            int(MIN_PANEL_HEIGHT_INCHES * self.dpi_y),
        )

        self._plot_factory:   Optional[PlotFactory]   = None
        self._update_factory: Optional[UpdateFactory] = None

        # Debounce timer for resize-relim
        self._resize_timer = QTimer(self)
        self._resize_timer.setSingleShot(True)
        self._resize_timer.setInterval(RESIZE_DEBOUNCE_MS)
        self._resize_timer.timeout.connect(self._on_resize)


        # React to selection changes
        self.appstate.selection_changed.connect(self._update_border)
        self._update_border()

    # ── Border styling ──────────────────────────────────────────────

    def _update_border(self, _selected=None):
        is_sel = (self.appstate.selected == self.index)
        color = BORDER_COLOR_SELECTED if is_sel else BORDER_COLOR_UNSELECTED
        self.setStyleSheet(
            f"QFrame#{self._obj_name} {{"
            f"  border: {BORDER_WIDTH_PX}px solid {color};"
            f"  border-radius: {BORDER_RADIUS_PX}px;"
            f"}}"
        )

    # ── Plot Factory ────────────────────────────────────────────────

    def set_plot_factory(self, factory: PlotFactory):
        """
        Register the function that creates a figure from scratch.

        Expected to mutate the PanelState in-place:
            factory(
                panel_state, scan_data, width_in, height_in, dpi, window
            ) -> None
        """
        self._plot_factory = factory

    def set_update_factory(self, factory: UpdateFactory):
        """
        Register an optional fast-update function (e.g. set_array).

        Expected signature:
            factory(panel_state, scan_data) -> bool
        """
        self._update_factory = factory

    # ── Event filter, handle events ─────────────────────────────────   

    def eventFilter(self, obj, event):
        """Catch right-clicks on the hosted canvas for selection."""
        if obj is self.canvas:
            # if event.type() == QEvent.Type.CursorChange:
            #     if not getattr(self, "_forcing_arrow_cursor", False):
            #         self._forcing_arrow_cursor = True
            #         self.canvas.setCursor(Qt.CursorShape.ArrowCursor)
            #         self._forcing_arrow_cursor = False
            #     return True
            handler = {
                QEvent.Type.MouseButtonPress: self._handle_mouse_press,
                # QEvent.Type.Wheel: self._handle_wheel,
                # QEvent.Type.NativeGesture: self._handle_gesture,
            }.get(event.type())
            
            if handler:
                return handler(event)
    
        return super().eventFilter(obj, event)

    # Mouse focus and right-click selection - qt
    def _handle_mouse_press(self, event):
        if event.button() == Qt.MouseButton.RightButton:
            self.appstate.selected = self.index
        return False
    
    # Zoom - mpl
    def _handle_zoom(self, event):
        if self.canvas is None:
            return
        ax = event.inaxes
        if ax is None:
            return
        scale = 0.9 if event.button == 'up' else 1.1
        xlim = ax.get_xlim()
        ylim = ax.get_ylim()
        xdata, ydata = event.xdata, event.ydata
        ax.set_xlim([xdata - (xdata - xlim[0]) * scale, xdata + (xlim[1] - xdata) * scale])
        ax.set_ylim([ydata - (ydata - ylim[0]) * scale, ydata + (ylim[1] - ydata) * scale])
        self.canvas.draw_idle()

    def _handle_double_click(self, event):
        """Emit the nearest radar gate when this panel is double-clicked."""
        if not event.dblclick or getattr(self.appstate, "type", None) == "spectra":
            return
        if event.inaxes is not self.state.ax:
            return
        if event.xdata is None or event.ydata is None:
            return

        panel_state = self.state
        if panel_state.grid is None or panel_state.displayed_data is None:
            return
        if self.appstate.scan_data is None:
            return

        xx, yy = panel_state.grid
        distance_squared = (
            (xx - event.xdata) ** 2
            + (yy - event.ydata) ** 2
        )
        if not np.any(np.isfinite(distance_squared)):
            return

        flat_index = np.nanargmin(distance_squared)
        i_theta, i_r = np.unravel_index(flat_index, xx.shape)
        scan_data = self.appstate.scan_data
        theta_neighbor_distances = []
        if i_theta > 0:
            theta_neighbor_distances.append(
                np.hypot(
                    xx[i_theta, i_r] - xx[i_theta - 1, i_r],
                    yy[i_theta, i_r] - yy[i_theta - 1, i_r],
                )
            )
        if i_theta + 1 < xx.shape[0]:
            theta_neighbor_distances.append(
                np.hypot(
                    xx[i_theta, i_r] - xx[i_theta + 1, i_r],
                    yy[i_theta, i_r] - yy[i_theta + 1, i_r],
                )
            )
        theta_gatewidth = (
            float(np.mean(theta_neighbor_distances))
            if theta_neighbor_distances
            else 0.0
        )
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

        payload = {
            "panel_number": self.index,
            "event_x": float(event.xdata),
            "event_y": float(event.ydata),
            "i_theta": int(i_theta),
            "i_r": int(i_r),
            "theta_center": float(scan_data.az[i_theta]),
            "r_center": float(scan_data.rkm[i_r]),
            "x_center": float(xx[i_theta, i_r]),
            "y_center": float(yy[i_theta, i_r]),
            "value": panel_state.displayed_data[i_theta, i_r],
            "theta_gatewidth": theta_gatewidth,
            "button": button,
            "key": event.key,
            "modifiers": modifiers,
        }
        self.appstate.panel_double_clicked.emit(payload)

    # ── Canvas lifecycle ────────────────────────────────────────────

    def set_canvas(self, new_canvas: FigureCanvasQTAgg | None):
        """Replace the current canvas (full replot path)."""
        # Give the replacement a parent immediately.  In particular on Windows,
        # a parentless QWidget is treated as a top-level window.
        if new_canvas is not None:
            new_canvas.setParent(self)

        if self.canvas is not None:
            self.appstate.plot_controller.unregister_panel(self.index)
            self.lims.unregister_axes(self)

            if self._axes is not None:
                for callback in self._axes_callbacks:
                    self._axes.callbacks.disconnect(callback)
            self._axes = None
            self._axes_callbacks = []

            for callback in self._mouse_callbacks:
                self.canvas.mpl_disconnect(callback)
            self._mouse_callbacks.clear()

            if self.toolbar is not None:
                self.toolbar.hide()
                self.toolbar.deleteLater()
                self.toolbar = None

            self.canvas.removeEventFilter(self)
            self._inner_layout.removeWidget(self.canvas)
            self.canvas.hide()
            self.canvas.deleteLater()

        self.canvas = new_canvas
        if new_canvas is not None:
            self._inner_layout.addWidget(new_canvas)
            new_canvas.installEventFilter(self)

    # ── Replot self  ────────────────────────────────────────────────

    def replot(self):
        if self._plot_factory is None:
            return
        ps = self.state
        if hasattr(self.appstate, "scan_data") and self.appstate.scan_data is None:
            if self.canvas is not None:
                self.set_canvas(None)
            ps.fig = ps.ax = ps.plot = ps.cb = ps.grid = ps.displayed_data = None
            return
        dpi = self.display_dpi

        if self.canvas is not None:
            width_px = self.canvas.width()
            height_px = self.canvas.height()
        else:
            margins = self._inner_layout.contentsMargins()
            width_px = self.width() - margins.left() - margins.right()
            height_px = self.height() - margins.top() - margins.bottom()

        width_inches = max(width_px, 1) / dpi
        height_inches = max(height_px, 1) / dpi
        previous_figure = ps.fig
        self._plot_factory(
            ps,
            self.appstate,
            width_inches,
            height_inches,
            dpi,
            self.window(),
        )
        
        if ps.fig is None or ps.fig is previous_figure:
            return

        canvas = FigureCanvasQTAgg(ps.fig)
        self.set_canvas(canvas)

        if self.canvas is None:
            return

        ps.w = self.canvas.width()
        ps.h = self.canvas.height()

        self._mouse_callbacks.append(self.canvas.mpl_connect(
            'button_press_event', ps.double_click_handler or self._handle_double_click
        ))

        class NoPanCursorToolbar(NavigationToolbar2QT):
            def _update_cursor(self, event):
                if self._last_cursor != Cursors.POINTER:
                    self.canvas.set_cursor(Cursors.POINTER) #type: ignore
                    self._last_cursor = Cursors.POINTER
        if ps.connect_navigation is not None:
            self._mouse_callbacks.extend(ps.connect_navigation(self.canvas))
        else:
            self._mouse_callbacks.append(self.canvas.mpl_connect('scroll_event', self._handle_zoom))
            self.toolbar = NoPanCursorToolbar(self.canvas, self)
            self.toolbar.hide()
            self.toolbar.pan()

        self.lims.register_axes(self, self.canvas, ps.ax)
        self._axes = ps.ax
        self._axes_callbacks = [
            ps.ax.callbacks.connect('xlim_changed', self.on_xlim_change),
            ps.ax.callbacks.connect('ylim_changed', self.on_ylim_change),
        ]
        self.appstate.plot_controller.rebuild_panel(
            self.index,
            ps.ax,
            self.canvas,
        )

    # ── Resize → relim (no replot) ──────────────────────────────────

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.index != 0:
            return
        self._resize_timer.start()

    def _on_resize(self):
        if self.canvas is None:
            return
        ps = self.state
        # Plots with custom navigation manage their own data limits.
        if ps.connect_navigation is not None:
            return
        if ps.ax is None or ps.xlim is None or ps.ylim is None or ps.w is None or ps.h is None:
            return

        new_w = self.canvas.width()
        new_h = self.canvas.height()
        if new_w <= 0 or new_h <= 0:
            return
        
        old_w = ps.w
        old_h = ps.h

        old_dx = (ps.xlim[1] - ps.xlim[0])
        old_dy = (ps.ylim[1] - ps.ylim[0])

        new_dx = old_dx * (new_w/old_w)
        new_dy = old_dy * (new_h/old_h)

        x_center = ps.xlim[0] + old_dx/2
        y_center = ps.ylim[0] + old_dy/2

        new_xlim = (x_center - new_dx/2, x_center + new_dx/2)
        new_ylim = (y_center - new_dy/2, y_center + new_dy/2)

        ps.ax.set_xlim(new_xlim)
        ps.ax.set_ylim(new_ylim)

        ps.w = new_w
        ps.h = new_h
        ps.xlim = new_xlim
        ps.ylim = new_ylim

        self.canvas.draw_idle()

    def on_xlim_change(self, ax):
        self.state.xlim = ax.get_xlim()

    def on_ylim_change(self, ax):
        self.state.ylim = ax.get_ylim()

    # ── Geometry helpers (inches) ───────────────────────────────────

    @property
    def width_inches(self) -> float:
        dpi = self.logicalDpiX() * self.device_pixel_ratio
        return self.width() / max(dpi, 72)

    @property
    def height_inches(self) -> float:
        dpi = self.logicalDpiY() * self.device_pixel_ratio
        return self.height() / max(dpi, 72)
    
    @property
    def display_dpi(self) -> float:
        return max(self.logicalDpiX() * self.device_pixel_ratio, 72)
