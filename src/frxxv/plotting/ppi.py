"""
Placeholder plotting module.

create_test_figure  — generates a fake PPI for testing the framework.
demo_plot_factory   — a PlotFactory-compatible wrapper around it.

Replace or adapt these with your real plotPPI.
"""
from __future__ import annotations

from frxx.viz.plotMoments import plotPPI, updatePPIAxesText
from frxxv.quadmesh.radial import RadialMeshDraw

def ppi_factory(
    panel_state,
    app_state,
    width_inches,
    height_inches,
    dpi,
    window,
):
    """
    A PlotFactory compatible with PanelGrid.set_plot_factory().
    Uses create_test_figure for demonstration.
    """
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

    ranges = data.rkm
    azimuths = data.az
    elevation = data.fixedAngle
    cache = app_state.radial_geometry
    geometry, bounds = cache.lookup(ranges, azimuths, elevation)

    # Geometry: (xx, yy, corners).
    fig, ax, mesh, cb, geometry = plotPPI(
        resolved.data,
        title=resolved.title,
        units=resolved.units,
        rangesKM=ranges,
        azimuths=azimuths,
        elevation=elevation,
        width=width_inches, 
        aspectRatioWH=width_inches/height_inches,
        dpi = dpi,
        xlim=panel_state.xlim,
        yCenter=y_center,
        clims=(resolved.vmin, resolved.vmax, resolved.nticks),
        cmap=resolved.cmap,
        backend=False,
        geometry=geometry,
    )
    if no_product:
        cb.remove()
        cb = None
    if bounds is None:
        bounds = cache.store(ranges, azimuths, elevation, geometry)
    mesh.draw = RadialMeshDraw(mesh, ranges, bounds)
    panel_state.fig      = fig
    panel_state.ax       = ax
    panel_state.plot     = mesh
    panel_state.cb       = cb
    panel_state.grid     = geometry[:2]
    panel_state.displayed_data = resolved.data[:geometry[0].shape[0]]
    panel_state.xlim     = tuple(ax.get_xlim())
    panel_state.ylim     = tuple(ax.get_ylim())
    panel_state.updater  = updatePPIAxesText
