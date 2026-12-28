"""PPI plotting factory delegating to frxx.viz.plotMoments.plotPPI."""
from __future__ import annotations

import numpy as np

from frxx.viz.plotMoments import plotPPI, updatePPIAxesText


def _common_click_fields(panel_index: int, event) -> dict:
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
    return {
        "panel_number": panel_index,
        "event_x": float(event.xdata),
        "event_y": float(event.ydata),
        "button": button,
        "key": event.key,
        "modifiers": modifiers,
    }


def _make_ppi_double_click_handler(panel_state, app_state):
    def handle_double_click(event):
        if not event.dblclick or event.inaxes is not panel_state.ax:
            return
        if event.xdata is None or event.ydata is None:
            return
        if panel_state.displayed_data is None or app_state.scan_data is None:
            return
        artist = panel_state.plot
        if artist is None or not hasattr(artist, "pick_gate"):
            return

        hit = artist.pick_gate(event.xdata, event.ydata)
        if hit is None:
            return
        i_theta, i_r = hit
        x_center, y_center = artist.gate_center_xy(i_theta, i_r)
        n_rays = panel_state.displayed_data.shape[0]
        neighbor_distances = []
        if i_theta > 0:
            nx, ny = artist.gate_center_xy(i_theta - 1, i_r)
            neighbor_distances.append(np.hypot(x_center - nx, y_center - ny))
        if i_theta + 1 < n_rays:
            nx, ny = artist.gate_center_xy(i_theta + 1, i_r)
            neighbor_distances.append(np.hypot(x_center - nx, y_center - ny))
        gatewidth = float(np.mean(neighbor_distances)) if neighbor_distances else 0.0

        panel_index = app_state.panels.index(panel_state)
        scan_data = app_state.scan_data
        payload = {
            **_common_click_fields(panel_index, event),
            "i_theta": int(i_theta),
            "i_r": int(i_r),
            "theta_center": float(scan_data.az[i_theta]),
            "r_center": float(scan_data.rkm[i_r]),
            "x_center": float(x_center),
            "y_center": float(y_center),
            "value": panel_state.displayed_data[i_theta, i_r],
            "gatewidth": gatewidth,
        }
        app_state.panel_double_clicked.emit(payload)

    return handle_double_click


def ppi_factory(
    panel_state,
    app_state,
    width_inches,
    height_inches,
    dpi,
    window,
):
    """Create a PPI Figure via frxx.viz.plotMoments.plotPPI."""
    data = app_state.scan_data
    product = panel_state.product
    no_product = product is None
    if no_product:
        resolved = window.product_manager.no_product()
    else:
        resolved = window.product_manager.resolve(product)
    if data is None or resolved is None:
        return

    y_center = None
    if panel_state.ylim is not None:
        y_center = (panel_state.ylim[0] + panel_state.ylim[1]) / 2

    fig, ax, plot, cb = plotPPI(
        resolved.data,
        title=resolved.title,
        units=resolved.units,
        rangesKM=data.rkm,
        azimuths=data.az,
        elevation=data.fixedAngle,
        width=max(float(width_inches), 2.0),
        aspectRatioWH=width_inches / height_inches,
        dpi=dpi,
        xlim=panel_state.xlim,
        yCenter=y_center,
        clims=(resolved.vmin, resolved.vmax, resolved.nticks),
        cmap=resolved.cmap,
        backend=False,
    )
    if no_product:
        cb.remove()
        cb = None

    panel_state.fig = fig
    panel_state.ax = ax
    panel_state.plot = plot
    panel_state.cb = cb
    panel_state.grid = None
    panel_state.displayed_data = plot.get_array()
    panel_state.xlim = tuple(ax.get_xlim())
    panel_state.ylim = tuple(ax.get_ylim())
    panel_state.updater = updatePPIAxesText
    panel_state.double_click_handler = _make_ppi_double_click_handler(panel_state, app_state)
