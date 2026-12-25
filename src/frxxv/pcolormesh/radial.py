"""Screen-resolution radial meshes backed by the original Matplotlib artist."""

import math

import numpy as np
from matplotlib.backends.backend_agg import RendererAgg
from matplotlib.collections import QuadMesh


class RadialMeshDraw:
    """Cache a display mesh with angles on rows and range gates on columns.

    The range centers must use the same distance units as the plotted axes.
    """

    def __init__(self, mesh, ranges):
        self.mesh = mesh
        self.coordinates = mesh.get_coordinates()
        self.gate_spacing = float(np.min(np.diff(ranges))) if len(ranges) > 1 else 0
        self.source = None
        self.color_style = None
        self.display_mesh = None

    def _gate_stride(self):
        if not self.gate_spacing > 0:
            return 1
        matrix = self.mesh.get_transform().get_affine().get_matrix()
        pixels_per_unit = max(math.hypot(*matrix[:2, axis]) for axis in (0, 1))
        pixels_per_gate = pixels_per_unit * self.gate_spacing
        if not 0 < pixels_per_gate < 0.5:
            return 1
        gates = self.coordinates.shape[1] - 1
        return 2 ** int(math.log2(min(gates, 1 / pixels_per_gate)))

    def _build_mesh(self, source, stride):
        mesh = self.mesh
        gate_count = source.shape[1]
        edges = np.r_[np.arange(0, gate_count, stride), gate_count]
        gates = (edges[:-1] + edges[1:] - 1) // 2
        coordinates = self.coordinates if stride == 1 else self.coordinates[:, edges, :]
        values = source if stride == 1 else source[:, gates]
        colors = mesh.to_rgba(values, alpha=mesh.get_alpha()).reshape(-1, 4)

        display = QuadMesh(
            coordinates,
            transform=mesh.get_transform(),
            facecolors=colors,
            edgecolors="none",
            antialiased=False,
        )
        display.set_figure(mesh.get_figure())
        display.axes = mesh.axes
        display.set_clip_on(mesh.get_clip_on())
        display.set_clip_box(mesh.get_clip_box())
        display.set_clip_path(mesh.get_clip_path())
        return display

    def __call__(self, renderer):
        mesh = self.mesh
        source = mesh.get_array()
        if (
            not isinstance(renderer, RendererAgg)
            or mesh.get_figure().canvas.is_saving()
            or not mesh.get_transform().is_affine
            or source is None
            or source.ndim != 2
            or np.ndim(mesh.get_alpha()) != 0
        ):
            QuadMesh.draw(mesh, renderer)
            return
        if not mesh.get_visible():
            return

        cmap = mesh.get_cmap()
        stride = self._gate_stride()
        style = (
            stride, id(mesh.norm), id(cmap), mesh.get_clim(), mesh.get_alpha(),
            tuple(cmap.get_bad()), tuple(cmap.get_under()), tuple(cmap.get_over()),
        )
        if self.source is not source or self.color_style != style:
            self.display_mesh = self._build_mesh(source, stride)
            self.source = source
            self.color_style = style

        self.display_mesh.draw(renderer)
        mesh.stale = False
