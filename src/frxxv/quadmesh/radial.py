"""Screen-resolution radial meshes backed by the original Matplotlib artist."""

import math
from functools import cached_property

import numpy as np
from matplotlib.backends.backend_agg import RendererAgg
from matplotlib.collections import QuadMesh


class RadialMeshBounds:
    """Corner coordinates and viewport bounds shared by meshes on the same grid."""
    RAYS_PER_BLOCK = 16
    GATES_PER_BLOCK = 128

    def __init__(self, coordinates):
        self.coordinates = coordinates
        self.ray_edges = self._block_edges(self.coordinates.shape[0] - 1, self.RAYS_PER_BLOCK)
        self.gate_edges = self._block_edges(self.coordinates.shape[1] - 1, self.GATES_PER_BLOCK)

    @staticmethod
    def _block_edges(count, block_size):
        return np.r_[np.arange(0, count, block_size), count]

    @cached_property
    def block_bounds(self):
        starts = self.gate_edges[:-1]
        ends = self.gate_edges[1:]
        boxes = []
        for first, last in zip(self.ray_edges[:-1], self.ray_edges[1:]):
            corners = self.coordinates[first:last + 1]
            low = corners.min(axis=0)
            high = corners.max(axis=0)
            # Include the rightmost corner of each block in its bounds.
            block_low = np.minimum(np.minimum.reduceat(low[:-1], starts, axis=0), low[ends])
            block_high = np.maximum(np.maximum.reduceat(high[:-1], starts, axis=0), high[ends])
            boxes.append(np.stack((block_low, block_high), axis=1))
        return np.stack(boxes)


class RadialGeometryCache:
    """Keep one window's most recently used gate centers and corners."""

    def __init__(self):
        self.geometry = None
        self.bounds = None

    def lookup(self, ranges, azimuths, elevation):
        if (
            self.geometry is not None
            and elevation == self.elevation
            and ranges.dtype == self.ranges.dtype
            and azimuths.dtype == self.azimuths.dtype
            and np.array_equal(ranges, self.ranges)
            and np.array_equal(azimuths, self.azimuths)
        ):
            return self.geometry, self.bounds
        return None, None

    def store(self, ranges, azimuths, elevation, geometry):
        self.ranges = ranges.copy()
        self.azimuths = azimuths.copy()
        self.elevation = elevation
        self.geometry = geometry
        self.bounds = RadialMeshBounds(geometry[2])
        return self.bounds


class RadialMeshDraw:
    """Cache a display mesh with angles on rows and range gates on columns.

    The range centers must use the same distance units as the plotted axes.
    """

    def __init__(self, mesh, ranges, bounds=None):
        self.mesh = mesh
        self.coordinates = mesh.get_coordinates()
        self.bounds = bounds if bounds is not None else RadialMeshBounds(self.coordinates)
        self.gate_spacing = float(np.min(np.diff(ranges))) if len(ranges) > 1 else 0
        self.source = None
        self.color_style = None
        self.display_mesh = None

    def _visible_window(self, stride):
        bounds = self.bounds
        full = (0, bounds.ray_edges[-1], 0, bounds.gate_edges[-1])
        clip = self.mesh.get_clip_box()
        if not self.mesh.get_clip_on() or clip is None or stride > bounds.GATES_PER_BLOCK:
            return full

        x0, y0, x1, y1 = clip.extents
        # Agg rounds its clip rectangle to whole pixels.
        corners = [(x0 - 1, y0 - 1), (x0 - 1, y1 + 1), (x1 + 1, y0 - 1), (x1 + 1, y1 + 1)]
        viewport = self.mesh.get_transform().inverted().transform(corners)
        low = bounds.block_bounds[:, :, 0]
        high = bounds.block_bounds[:, :, 1]
        visible = np.all((low <= viewport.max(axis=0)) & (high >= viewport.min(axis=0)), axis=-1)
        rays, gates = np.nonzero(visible)
        if not len(rays):
            return None

        # Keep a rectangular window so each panel still makes one mesh draw.
        return (
            bounds.ray_edges[rays.min()], bounds.ray_edges[rays.max() + 1],
            bounds.gate_edges[gates.min()], bounds.gate_edges[gates.max() + 1],
        )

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

    def _build_mesh(self, source, stride, window):
        mesh = self.mesh
        ray_first, ray_stop, gate_first, gate_stop = window
        if stride == 1:
            coordinates = self.coordinates[ray_first:ray_stop + 1, gate_first:gate_stop + 1]
            values = source[ray_first:ray_stop, gate_first:gate_stop]
        else:
            edges = np.r_[np.arange(gate_first, gate_stop, stride), gate_stop]
            gates = (edges[:-1] + edges[1:] - 1) // 2
            coordinates = self.coordinates[ray_first:ray_stop + 1, edges]
            values = source[ray_first:ray_stop, gates]
        colors = mesh.to_rgba(values, alpha=mesh.get_alpha()).reshape(-1, 4)

        display = QuadMesh(
            np.ascontiguousarray(coordinates),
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
        window = self._visible_window(stride)
        style = (
            stride, window, id(mesh.norm), id(cmap), mesh.get_clim(), mesh.get_alpha(),
            tuple(cmap.get_bad()), tuple(cmap.get_under()), tuple(cmap.get_over()),
        )
        if self.source is not source or self.color_style != style:
            self.display_mesh = None if window is None else self._build_mesh(source, stride, window)
            self.source = source
            self.color_style = style

        if self.display_mesh is not None:
            self.display_mesh.draw(renderer)
        mesh.stale = False
