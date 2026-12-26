"""Launch the IQ QC window from the frxx CLI."""

from functools import partial
from importlib import resources
from pathlib import Path

from frxx.utils import pathUtils

from frxxv.app import create_application
from frxxv.plotting.pointing import load_pointing, pointing_factory
from frxxv.shell.qc import SweepEditor
from frxxv.state import WindowState
from frxxv.windows.data_window import DataWindow


def run(directory: Path, *, initial_qc: str | None = None) -> str | None:
    directory = directory.resolve()
    if not directory.is_dir():
        raise NotADirectoryError(f"Not a directory: {directory}")
    files = [path for path in pathUtils.globPath("frxxIQ.*.nc", root_dir=directory, normalize=False)
             if path.is_file()]
    if not files:
        raise ValueError(f"No frxxIQ.*.nc files found in {directory}")
    blocks = load_pointing(files)
    if not blocks:
        raise ValueError(f"No pulses in frxxIQ files in {directory}")

    icon = resources.files("frxxv").joinpath("assets", "frxx_icon.png")
    with resources.as_file(icon) as icon_path:
        app = create_application(str(icon_path))
        state = WindowState(directory, fixed_layout="1x1", parent=app)
        window = DataWindow(f"Frxx IQ QC — {directory}", state, data_window_type="qc", sweep_tools=False)
        window.resize(900, 550)
        editor = SweepEditor(
            blocks,
            state.plot_controller,
            window.shell_output,
            window.close,
            source_dir=directory,
        )
        window.shell_commands.update(editor.commands)
        panel, = window.panel_grid.panels
        panel.state.double_click_handler = editor.click
        panel.set_plot_factory(partial(pointing_factory, blocks=blocks))
        panel.replot()
        if initial_qc is not None:
            editor.load_plan(initial_qc)
        window.show()
        app.exec()
        return editor.qc_json
