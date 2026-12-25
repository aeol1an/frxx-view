"""Parallel frxx moments and spectra indexed by the same filenames."""

from pathlib import Path

from PySide6.QtCore import QObject, Signal

from frxx.io import DelayedCompute
from frxx.utils import pathUtils

from ..case_ingest import CaseIngest


PREFIX = {"moments": "cfrad.frxxM.", "spectra": "frxxS."}


def frxx_files(directory, kind):
    return [path for path in pathUtils.globPath(f"{PREFIX[kind]}*.nc", root_dir=directory, normalize=False)
            if path.is_file()]


class FrxxCase(QObject):
    position_changed = Signal(object, int, object)

    def __init__(self, directory, loader, momentdir=None, spectradir=None):
        super().__init__()
        self.directory = Path(directory).resolve()
        self.loader = loader
        self.tracks = {}
        explicit = momentdir is not None or spectradir is not None
        paths = {}
        for kind, folder in (("moments", momentdir), ("spectra", spectradir)):
            if explicit and folder is None:
                continue
            root = Path(folder).expanduser().resolve() if folder is not None else self.directory
            if not root.is_dir():
                raise NotADirectoryError(root)
            files = frxx_files(root, kind)
            if folder is not None and not files:
                raise ValueError(f"No frxx {kind} files in {root}")
            if files:
                paths[kind] = {path.name.removeprefix(PREFIX[kind]): path for path in files}
        self.keys = sorted(set().union(*(files.keys() for files in paths.values())))
        self.moment_files = self._aligned(paths, "moments")
        self.spectra_files = self._aligned(paths, "spectra")

    def _aligned(self, paths, kind):
        return [paths[kind].get(key) for key in self.keys] if kind in paths else None

    def files_for(self, kind):
        return self.moment_files if kind == "moments" else self.spectra_files

    def track(self, kind):
        if kind not in self.tracks:
            self.tracks[kind] = FrxxTrack(self, kind)
        return self.tracks[kind]

    def resolve(self, current_file, field, kind):
        recipe = DelayedCompute.fromFile(current_file)
        by_field = {name: step for step in recipe.computations for name in step.retVars}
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
        files = [matches.get(key) for key in self.keys]
        if kind == "moments":
            self.moment_files = files
        else:
            self.spectra_files = files
        if kind in self.tracks:
            self.tracks[kind].update()
        return len(matches)


class FrxxTrack(CaseIngest):
    """One window's view of the shared, aligned filename list."""

    def __init__(self, shared, kind):
        self.shared = shared
        self.kind = kind
        first = next((path for path in shared.files_for(kind) or () if path is not None), None)
        super().__init__(first.parent if first is not None else shared.directory, shared.loader)

    def update(self):
        self.files = self.shared.files_for(self.kind) or []

    def load_file(self, index, last_sweep=False, *, sweep_number=None):
        if not 0 <= index < len(self.files):
            raise IndexError(f"File index {index} is outside the frxx case")
        path = self.files[index]
        opened = self._loader(path) if path is not None else None
        if opened is not None:
            if sweep_number is not None:
                numbers = opened.ds["sweep_number"].values.tolist()
                if sweep_number in numbers:
                    opened.select_sweep(numbers.index(sweep_number))
                else:
                    opened.close()
                    opened = None
            elif last_sweep:
                opened.lastSweep()
        previous = self.data
        self.current, self.data = index, opened
        if previous is not None:
            previous.close()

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
