"""Application-level case and sweep navigation."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject

from frxxv.ingest.case_ingest import CaseIngest
from frxxv.ingest.case_types.frxx_case import FrxxTrack
from frxxv.ingest.file_ingestible import FileIngestible
from frxxv.state import AppState


class FileManager(QObject):
    def __init__(self, state: AppState, parent: QObject | None = None):
        super().__init__(parent)
        self.state = state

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

    def set_case(self, case: CaseIngest, initial_index: int = 0):
        """Set the program's case and load the requested initial file."""
        self.state.case = case
        if case.files:
            if initial_index < 0 or initial_index >= len(case.files):
                raise IndexError(
                    f"File index {initial_index} is out of bounds for "
                    f"a case with {len(case.files)} files"
                )
            case.load_file(initial_index)
            self._publish_scan_change(sync=False)
        elif initial_index != 0:
            raise IndexError(
                f"File index {initial_index} is out of bounds for an empty case"
            )
        if isinstance(case, FrxxTrack):
            case.shared.position_changed.connect(self._follow_position)

    def navigate(self, delta: int) -> bool:
        """Move through sweeps, crossing file boundaries as needed."""
        case = self.case
        index, data = case.current, case.data
        sweep = data.sweep if data is not None else None
        halted = case.navigate_sweeps(delta)
        if case.current != index or case.data is not data or getattr(case.data, "sweep", None) != sweep:
            self._publish_scan_change()
        return halted

    def load_file(self, index: int, last_sweep: bool = False):
        """Load a file by index at its first or last sweep."""
        if not self.case.files:
            return
        if index < 0 or index >= len(self.case.files):
            raise IndexError(
                f"File index {index} is out of bounds for "
                f"a case with {len(self.case.files)} files"
            )
        self.case.load_file(index, last_sweep=last_sweep)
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

    def step_radial(self, direction: int):
        data = self.case.data
        if data is not None and 0 <= data.ray + direction < data.ray_count:
            data.ray += direction
            self._publish_scan_change(sync=False)

    def sync_position(self):
        case = self.case
        if isinstance(case, FrxxTrack):
            number = case.data.sweep_number if case.data is not None else None
            case.shared.position_changed.emit(case, case.current, number)

    def _follow_position(self, sender, index, sweep_number):
        case = self.case
        if sender is case or not isinstance(case, FrxxTrack) or not case.files:
            return
        if (index == case.current and case.data is not None and case.data.sweep_number == sweep_number
                and case.data.filename == case.current_file):
            return
        case.load_file(index, sweep_number=sweep_number)
        self._publish_scan_change(sync=False)

    def _publish_scan_change(self, *, sync=True):
        if self.case.data is None:
            self.state.scan_metadata = {"instrument_name": "No matching sweep"}
        else:
            self._update_scan_metadata(self.case.data)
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
            target_angle = f"Radial {data.ray}  AZ={data.az[data.ray]:.1f}°"
        self.state.scan_metadata = {
            "instrument_name": data.instrumentName,
            "scan_time": data.constructTimeStr(),
            "target_angle": target_angle,
        }
