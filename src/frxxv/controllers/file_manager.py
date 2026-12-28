"""Application-level case and sweep navigation."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject

from frxxv.ingest.case_ingest import CaseIngest
from frxxv.ingest.case_types.frxx_case import FrxxTrack, FrxxWindowSignals
from frxxv.ingest.file_ingestible import FileIngestible
from frxxv.state import AppState


class FileManager(QObject):
    def __init__(self, state: AppState, parent: QObject | None = None):
        super().__init__(parent)
        self.state = state
        self._signals = None

    # ── Public API ──────────────────────────────────────────────────

    @property
    def case(self) -> CaseIngest:
        return self.state.case

    @property
    def current_file(self) -> Optional[Path]:
        return self.case.current_file

    @property
    def file_count(self) -> int:
        return len(self.case.files)

    def set_case(self, case: CaseIngest, initial_index: int = 0, *, reference=None):
        """Set the program's case and load the requested initial file."""
        self.state.case = case
        if case.files:
            if initial_index < 0 or initial_index >= len(case.files):
                raise IndexError(
                    f"File index {initial_index} is out of bounds for "
                    f"a case with {len(case.files)} files"
                )
            if isinstance(case, FrxxTrack):
                case.load_file(
                    initial_index, sweep_number=getattr(reference, "sweep_number", None), reference=reference,
                )
            else:
                case.load_file(initial_index)
            self._publish_scan_change(sync=False, reference=reference)
        elif initial_index != 0:
            raise IndexError(
                f"File index {initial_index} is out of bounds for an empty case"
            )
        if isinstance(case, FrxxTrack):
            self._signals = case.shared.window_manager.signals(FrxxWindowSignals)
            self._signals.sweep_changed.connect(self._follow_position)

    def close(self):
        signals = self._signals
        if signals is None:
            return
        signals.sweep_changed.disconnect(self._follow_position)
        self._signals = None
        self.case.close()
        if self.state.type == "spectra":
            signals.spectra_view_changed.emit(None)

    def navigate(self, delta: int) -> bool:
        """Move through sweeps, crossing file boundaries as needed."""
        case = self.case
        index, data = case.current, case.data
        sweep = data.sweep if data is not None else None
        halted = case.navigate_sweeps(delta)
        if case.current != index or case.data is not data or getattr(case.data, "sweep", None) != sweep:
            self._publish_scan_change()
        return halted

    def load_file(self, index: int, last_sweep: bool = False, *, sweep_index: int | None = None):
        """Load a file by index at its first or last sweep."""
        if not self.case.files:
            return
        if index < 0 or index >= len(self.case.files):
            raise IndexError(
                f"File index {index} is out of bounds for "
                f"a case with {len(self.case.files)} files"
            )
        if sweep_index is None:
            self.case.load_file(index, last_sweep=last_sweep)
        else:
            self.case.load_file(index, sweep_index=sweep_index)
        self._publish_scan_change()

    def reload_current(self, sweep: int = 0):
        """Reload the current file and restore a valid sweep position."""
        if not self.case.files:
            return
        self.case.load_file(self.case.current)
        if self.case.data is None:
            self._publish_scan_change()
            return
        self.case.data.firstSweep()
        for _ in range(min(max(sweep, 0), self.case.data.nsweeps - 1)):
            self.case.data.nextSweep()
        self._publish_scan_change()

    def step_radial(self, delta: int) -> bool:
        """Move within the current sweep and report whether a boundary was hit."""
        data = self.case.data
        if data is None or not delta:
            return False
        ray_count = data.ray_count
        if not ray_count:
            return False
        target = data.ray + delta
        ray = min(max(target, 0), ray_count - 1)
        if ray != data.ray:
            data.ray = ray
            self.state.remember_spectra_target(data)
            self._publish_scan_change(sync=False, sweep_changed=False)
        return ray != target

    def sync_position(self):
        case = self.case
        if self._signals is not None:
            number = case.data.sweep_number if case.data is not None else None
            self._signals.sweep_changed.emit(case, case.current, number)

    def _follow_position(self, sender, index, sweep_number):
        case = self.case
        if sender is case or not isinstance(case, FrxxTrack) or not case.files:
            return
        reference = sender.data
        if case.follow_position(index, sweep_number, reference):
            self._publish_scan_change(sync=False, reference=reference)

    def _publish_scan_change(self, *, sync=True, sweep_changed=True, reference=None):
        data = self.case.data
        if sweep_changed and isinstance(self.case, FrxxTrack):
            mode_source = reference if reference is not None else data
            if mode_source is not None:
                self.case.shared.scan_mode = mode_source.scan_mode
            if data is not None and self.state.type == "spectra":
                self.state.restore_spectra_ray(data)
        if data is None:
            self.state.scan_metadata = {"instrument_name": "No matching sweep"}
        else:
            self._update_scan_metadata(data)
        self.state.scan_changed.emit()
        if sync:
            self.sync_position()

    def _update_scan_metadata(self, data: FileIngestible):
        angle_name = {
            "ppi": "EL",
            "rhi": "AZ",
        }.get(self.state.type.lower(), "")
        target_angle = (
            f"{angle_name}={float(data.fixedAngle):.1f}°"
            if angle_name else ""
        )
        if self.state.type == "spectra":
            ray = data.ray
            target_angle = f"N={ray:d}, AZ={data.az[ray]:.1f}, EL={data.el[ray]:.1f}"
        self.state.scan_metadata = {
            "instrument_name": data.instrumentName,
            "scan_time": data.constructTimeStr(),
            "target_angle": target_angle,
        }
