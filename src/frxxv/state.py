"""
Central application state.

All shared mutable state lives in AppState.  Widgets observe it via
Qt signals — they never talk to each other directly.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple, Callable
from numpy.typing import NDArray

from PySide6.QtCore import QObject, Signal

from frxxv.config import DEFAULT_LAYOUT, LAYOUTS, NUM_PANELS, USER_CONFIG
from frxxv.ingest.file_ingestible import FileIngestible

if TYPE_CHECKING:
    from matplotlib.colors import Colormap

    from frxxv.controllers.file_manager import FileManager
    from frxxv.ingest.case_ingest import CaseIngest
    from frxxv.windows.data_window import DataWindow

@dataclass(frozen=True)
class ProductSpec:
    """Complete instructions for plotting one exact ingest product."""

    raw_field: str
    title: str
    cmap: str | Colormap
    vmin: float
    vmax: float
    nticks: int = 5
    units: str = ""
    registered_name: Optional[str] = None


@dataclass
class PanelState:
    """Per-panel mutable state."""
    #Set prior to factory creation
    product: Optional[ProductSpec] = None

    #Set by the factory
    fig: Any  = None          # matplotlib Figure
    ax: Any   = None          # matplotlib Axes
    plot: Any = None          # primary artist (QuadMesh, etc.)
    cb: Any   = None          # Colorbar (or None)
    grid: Optional[Tuple[NDArray, NDArray]] = None
    displayed_data: Optional[NDArray] = None
    xlim: Optional[Tuple[float, float]] = None
    ylim: Optional[Tuple[float, float]] = None
    updater: Optional[Callable] = None
    connect_navigation: Optional[Callable] = None
    double_click_handler: Optional[Callable] = None

    #set after factory to handle resizes
    w: int | None = None
    h: int | None = None
    


class WindowState(QObject):
    # ── Signals ─────────────────────────────────────────────────────
    layout_changed      = Signal(str)     # new layout key
    selection_changed   = Signal(object)  # Optional[int]
    scan_changed        = Signal()        # new scan data loaded
    panel_field_changed = Signal(int)     # index of panel whose field changed
    panel_double_clicked = Signal(dict)   # nearest gate information

    def __init__(
        self,
        starting_directory: Path,
        *,
        fixed_layout: str | None = None,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self.starting_directory = starting_directory.expanduser().resolve()
        self.fixed_layout = fixed_layout
        self._layout = fixed_layout or DEFAULT_LAYOUT
        self._selected: Optional[int] = None
        panel_count = len(LAYOUTS[fixed_layout]) if fixed_layout else NUM_PANELS
        self.panels: List[PanelState] = [PanelState() for _ in range(panel_count)]

        self.scan_metadata: Dict[str, str] = {
            "instrument_name": "",
            "scan_time": "",
            "target_angle": "",
        }

        from frxxv.controllers.plot_controller import PlotController

        self.plot_controller = PlotController(self)

    @property
    def layout(self) -> str:
        return self._layout

    @layout.setter
    def layout(self, value: str):
        if self.fixed_layout is None and value != self._layout:
            self._layout = value
            self.layout_changed.emit(value)

    @property
    def selected(self) -> Optional[int]:
        return self._selected

    @selected.setter
    def selected(self, value: Optional[int]):
        if value != self._selected:
            self._selected = value
            self.selection_changed.emit(value)


class AppState(WindowState):
    def __init__(
        self,
        starting_directory: Path,
        initial_index: int = 0,
        backend: str = "cfradial",
        parent: QObject | None = None,
        *,
        case=None,
    ):
        super().__init__(starting_directory, parent=parent)
        self.backend = backend
        self.type = "ppi"

        # Import locally because these application objects all depend on
        # AppState. AppState owns their construction and lifetime.
        from frxxv.controllers.file_manager import FileManager
        from frxxv.ingest.registry import create_case
        from frxxv.ingest.case_types.frxx_case import FrxxCase
        from frxxv.plotting.ppi import ppi_factory
        from frxxv.quadmesh.radial import RadialGeometryCache
        from frxxv.shell.moments import COMMANDS
        from frxxv.windows.data_window import DataWindow

        if case is None:
            case = create_case(backend, self.starting_directory)
            if isinstance(case, FrxxCase):
                case = case.track("moments" if case.moment_files is not None else "spectra")
        self.case: "CaseIngest" = case
        window_type = "moments"
        factory = ppi_factory
        if getattr(case, "kind", None) == "spectra":
            from frxxv.plotting.spectra import RangeWindow, spectra_factory
            from frxxv.shell.spectra import COMMANDS

            self.type = window_type = "spectra"
            self._layout = USER_CONFIG.user_config["SPECTA_DEFAULT_LAYOUT"]
            self.range_window = RangeWindow(self)
            factory = spectra_factory
        else:
            self.radial_geometry = RadialGeometryCache()
        self.file_manager: "FileManager" = FileManager(self, self)
        self.file_manager.set_case(self.case, initial_index=initial_index)

        self.main_window: "DataWindow" = DataWindow(
            "Frxx View — Spectra" if self.type == "spectra" else "Frxx View",
            state=self,
            shell_commands=COMMANDS,
            data_window_type=window_type,
        )

        for i, panel in enumerate(self.main_window.panel_grid.panels):
            panel.state.product = self.main_window.product_manager.select_initial(i)
            panel.set_plot_factory(factory)

        if self.scan_data is not None:
            self.scan_changed.emit()
        self.main_window.show()

    @property
    def scan_data(self) -> Optional[FileIngestible]:
        """Expose the active case's current file data for convenience."""
        return self.case.data
