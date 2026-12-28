"""Parallel frxx moments and spectra indexed by the same filenames."""

from dataclasses import dataclass
from functools import partial
from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, Signal

from frxx.io import DelayedCompute
from frxx.utils import pathUtils
from frxxv.controllers.window_manager import WindowManager

from ..case_ingest import CaseIngest


PREFIX = {"moments": "cfrad.frxxM.", "spectra": "frxxS."}
ANGLE_TOLERANCE = 0.1


def frxx_files(directory, kind):
    return [path for path in pathUtils.globPath(f"{PREFIX[kind]}*.nc", root_dir=directory, normalize=False)
            if path.is_file()]


def _directory_files(directory, kind, *, required=False):
    root = Path(directory).expanduser().resolve()
    if not root.is_dir():
        raise NotADirectoryError(f"Not a directory: {root}")
    files = frxx_files(root, kind)
    if required and not files:
        raise ValueError(f"No frxx {kind} files in {root}")
    return {path.name.removeprefix(PREFIX[kind]): path for path in files}


def _angles_match(reference, candidate):
    for name in ("az", "el"):
        first = np.asarray(getattr(reference, name))
        second = np.asarray(getattr(candidate, name))
        if first.shape != second.shape or not np.all(np.isfinite(first) & np.isfinite(second)):
            return False
        delta = first.astype(np.float64) - second
        if name == "az":
            delta = (delta + 180) % 360 - 180
        # Each angle can round by half a representable step when stored.
        rounding = (np.abs(np.spacing(first)) + np.abs(np.spacing(second))) / 2
        if np.any(np.abs(delta) > ANGLE_TOLERANCE + rounding.astype(np.float64)):
            return False
    return True


@dataclass(frozen=True)
class SpectraView:
    file_key: str
    sweep_number: int
    ray: int
    azimuth: float
    elevation: float
    range_limits: tuple[float, float]


class FrxxWindowSignals(QObject):
    sweep_changed = Signal(object, int, object)  # source track, file index, sweep number or None
    spectra_view_changed = Signal(object)  # SpectraView or None


class FrxxCase:
    def __init__(self, directory, loader, momentdir=None, spectradir=None, *, window_manager=None):
        self.directory = Path(directory).resolve()
        self.loader = loader
        self.tracks = {}
        self.scan_mode = "ppi"
        self.keys = []
        self._paths = {}
        for kind, folder in (("moments", momentdir), ("spectra", spectradir)):
            root = self.directory if folder is None else folder
            self._paths[kind] = _directory_files(root, kind, required=folder is not None)
        self._align_tracks()
        self.window_manager = window_manager if window_manager is not None else WindowManager()
        self.window_manager.register_signals(FrxxWindowSignals)
        for kind in PREFIX:
            self.window_manager.register_type(kind, partial(self._create_window, kind))
        self.window_manager.register_link(("moments", "spectra"), self._link_windows)

    def _create_window(self, kind, *, initial_index=0, source=None):
        from frxxv.state import AppState

        if not any(self.files_for(kind) or ()):
            raise ValueError(f"No matching frxx {kind} files")
        reference = None
        if source is not None:
            initial_index = source.case.current
            reference = source.scan_data
        return AppState(
            self.directory,
            backend="frxx",
            initial_index=initial_index,
            initial_reference=reference,
            parent=self.window_manager,
            case=self.track(kind),
        )

    def _link_windows(self, moments, spectra):
        from frxxv.controllers.spectra_overlay import SpectraOverlay

        signals = self.window_manager.signals(FrxxWindowSignals)
        return SpectraOverlay(moments, spectra, signals).disconnect

    def _align_tracks(self):
        previous = {
            kind: self.keys[track.current]
            for kind, track in self.tracks.items()
            if track.files
        }
        self.keys = sorted(self._paths["moments"].keys() | self._paths["spectra"].keys())
        self.moment_files = self._aligned("moments")
        self.spectra_files = self._aligned("spectra")
        indices = {key: index for index, key in enumerate(self.keys)}
        for kind, track in self.tracks.items():
            track.update()
            fallback = min(track.current, max(0, len(self.keys) - 1))
            track.current = indices.get(previous.get(kind), fallback)

    def _aligned(self, kind):
        paths = self._paths[kind]
        return [paths.get(key) for key in self.keys] if paths else None

    def files_for(self, kind):
        return self.moment_files if kind == "moments" else self.spectra_files

    def track(self, kind):
        if kind not in self.tracks:
            self.tracks[kind] = FrxxTrack(self, kind)
        return self.tracks[kind]

    def resolve(self, current_file, requested, kind, *, fields=()):
        by_field = {}
        if current_file is not None:
            recipe = DelayedCompute.fromFile(current_file)
            by_field = {name: step for step in recipe.computations for name in step.retVars}
        names = (*by_field, *fields)
        field = requested if requested in names else next(
            (name for name in names if name.casefold() == requested.casefold()), None,
        )
        if field is None:
            files = _directory_files(requested, kind, required=True)
        else:
            files = self._resolve_recipe(current_file, field, kind, by_field)
            if not files:
                return 0
        self._paths[kind] = files
        self._align_tracks()
        return len(files)

    def _resolve_recipe(self, current_file, field, kind, by_field):
        if field not in by_field:
            raise ValueError(f"No recipe for {field!r} in {current_file.name}")
        visited = set()
        directories = set()

        def visit(value):
            if isinstance(value, (list, tuple)):
                for item in value:
                    visit(item)
            elif isinstance(value, dict):
                if {"frxx_data_type", "path", "field"} <= value.keys():
                    path = pathUtils.resolveFilePath(value["path"], current_file)
                    if path == current_file:
                        visit_field(value["field"])
                    elif value["frxx_data_type"] == kind:
                        directories.add(path.parent)
                    return
                for item in value.values():
                    visit(item)

        def visit_field(name):
            if name in by_field and name not in visited:
                visited.add(name)
                visit(by_field[name].kwargs)

        visit_field(field)
        if not directories:
            raise ValueError(f"The recipe for {field!r} has no frxx {kind} dependency")
        matches = {}
        for directory in sorted(directories):
            for path in frxx_files(directory, kind):
                key = path.name.removeprefix(PREFIX[kind])
                if key in self.keys:
                    if key in matches and matches[key] != path:
                        raise ValueError(f"Multiple frxx {kind} files match {key}")
                    matches[key] = path
        return matches


class FrxxTrack(CaseIngest):
    """One window's view of the shared, aligned filename list."""

    def __init__(self, shared, kind):
        self.shared = shared
        self.kind = kind
        super().__init__(shared.directory, shared.loader)

    def update(self):
        self.files = self.shared.files_for(self.kind) or []
        first = next((path for path in self.files if path is not None), None)
        self.directory = first.parent if first is not None else self.shared.directory

    def close(self):
        if self.data is not None:
            self.data.close()
            self.data = None

    def load_file(self, index, last_sweep=False, *, sweep_number=None, reference=None, sweep_index=None):
        if not 0 <= index < len(self.files):
            raise IndexError(f"File index {index} is outside the frxx case")
        path = self.files[index]
        opened = self._loader(path) if path is not None else None
        if opened is not None:
            if sweep_index is not None:
                if not 0 <= sweep_index < opened.nsweeps:
                    opened.close()
                    raise IndexError(f"Sweep index {sweep_index} is outside {path.name}")
                opened.select_sweep(sweep_index)
            elif sweep_number is not None:
                numbers = opened.ds["sweep_number"].values.tolist()
                if sweep_number in numbers:
                    opened.select_sweep(numbers.index(sweep_number))
                else:
                    opened.close()
                    opened = None
            elif last_sweep:
                opened.lastSweep()
            if opened is not None and reference is not None and not _angles_match(reference, opened):
                opened.close()
                opened = None
        previous = self.data
        self.current, self.data = index, opened
        if previous is not None:
            previous.close()

    def follow_position(self, index, sweep_number, reference):
        if (index == self.current and self.data is not None and self.data.sweep_number == sweep_number
                and self.data.filename == self.current_file):
            if reference is None or _angles_match(reference, self.data):
                return False
            self.close()
        else:
            self.load_file(index, sweep_number=sweep_number, reference=reference)
        return True

    def navigate_sweeps(self, delta):
        direction = 1 if delta > 0 else -1
        for _ in range(abs(delta)):
            if self.data is not None:
                moved = self.data.nextSweep() if direction > 0 else self.data.prevSweep()
                if moved:
                    continue
            index = self.current + direction
            while 0 <= index < len(self.files) and self.files[index] is None:
                index += direction
            if not 0 <= index < len(self.files):
                return True
            self.load_file(index, last_sweep=direction < 0)
        return False
