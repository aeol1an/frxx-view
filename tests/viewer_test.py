"""Offscreen viewer tests using generated radar files."""

import json
import os
import sys
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import platformdirs
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from frxx import masks
from frxx.core import moments, spectra
from frxx.io import DelayedCompute, frxxDataFromFile


@pytest.fixture(scope="session")
def app(tmp_path_factory):
    config_dir = tmp_path_factory.mktemp("config")
    with patch.object(platformdirs, "user_config_dir", return_value=str(config_dir)):
        from frxx.viz import quadmesh
        from frxxv.config import USER_CONFIG

    assert USER_CONFIG.config_path.parent == config_dir
    quadmesh.install()
    platform = os.environ.get("QT_QPA_PLATFORM", "offscreen")
    with patch.dict(os.environ, {"QT_QPA_PLATFORM": platform}):
        return QApplication.instance() or QApplication(["Frxx View tests"])


@pytest.fixture
def windows(app):
    from frxxv.state import AppState

    states = []

    def open_window(*args, **kwargs):
        state = AppState(*args, **kwargs)
        states.append(state)
        return state

    yield open_window

    for state in states:
        state.main_window.close()
        if hasattr(state.scan_data, "close"):
            state.scan_data.close()


def _write_product(path, kind, dependency_path=None):
    data = moments() if kind == "moments" else spectra()
    coordinates = np.ones(4, dtype=np.float32)
    data.setInstrument("RaXPol", "OU", "Test")
    data.setVolume()
    data.setTime(np.arange(1.0, 5.0), 1.0, 4.0)
    data.setSweep()
    data.setRange(np.array([15, 45, 75, 105, 135], dtype=np.float32), True)
    data.setPosition(35, -97, 300)
    data.setScanningStrategy("ppi", 1)
    data.setAzimuth(np.arange(4, dtype=np.float32))
    data.setElevation(coordinates)
    data.setPulseWidthSeconds(coordinates * 1e-6)
    data.setPrtSeconds(coordinates * 1e-3)
    data.setWavelengthMeters(coordinates * 0.03)
    data.setPhaseDirection()
    data.setPol(1)
    data.setNoisedB([1])
    data.setBeamSpec(1, 0)
    data.setSNRThreshold([0])
    data.setPulseBoundaries(np.repeat(np.arange(4, dtype=np.int64)[:, None], 2, axis=1))

    if kind == "moments":
        data.setMask(np.zeros((4, 5), dtype=np.uint64), "")
        fields = ["DBZ", "DCAVDIFF"]
        values = np.ones((4, 5), dtype=np.float32)
        output_field = "DCAVDIFF"
        dependency = "spectra", "PSDH"
    else:
        data.setFourierSpec(4, 4)
        data.setMask([np.zeros((5, 4), dtype=np.uint64) for _ in range(4)], "")
        fields = ["PSDH", "sZDR", "sRHOHV"]
        values = [np.full((5, 4), i + 1, dtype=np.float32) for i in range(4)]
        output_field = "PSDH"
        dependency = "moments", "DBZ"

    for field in fields:
        data.addDataField(field, values, {"units": "dB"}, {})
    if dependency_path is not None:
        recipe = DelayedCompute(filePath=path)
        recipe.addComputation(
            "numpy.asarray",
            [output_field],
            {"a": recipe.dependency(dependency_path, *dependency)},
        )
        data.setDelayedCompute(recipe)
    data.save(path)


@pytest.fixture
def products(tmp_path):
    moment_dir = tmp_path / "moments"
    spectra_dir = tmp_path / "spectra"
    moment_dir.mkdir()
    spectra_dir.mkdir()
    moment = moment_dir / "cfrad.frxxM.a.nc"
    spectrum = spectra_dir / "frxxS.a.nc"
    _write_product(moment, "moments", spectrum)
    _write_product(spectrum, "spectra", moment)
    _write_product(moment_dir / "cfrad.frxxM.b.nc", "moments")
    _write_product(spectra_dir / "frxxS.c.nc", "spectra")
    return moment, spectrum


def test_resolve_parallel_file_lists(products, windows):
    from frxxv.ingest.registry import create_case, select_backend

    moment, spectrum = products
    assert select_backend(moment.parent, "auto") == "frxx"
    case = create_case("frxx", moment.parent)
    assert case.spectra_files is None
    moment_state = windows(moment.parent, backend="frxx", case=case.track("moments"))
    moment_state.main_window._run_command(":resolvespectra DCAVDIFF")
    assert case.spectra_files == [spectrum, None]

    case = create_case("frxx", spectrum.parent)
    assert case.moment_files is None
    assert case.resolve(spectrum, "PSDH", "moments") == 1
    assert case.moment_files == [moment, None]


def test_spectra_controls_and_paired_navigation(products, windows, monkeypatch):
    from frxx.viz import plotSpectra
    from frxxv.ingest.registry import create_case

    topo_calls = []

    def fake_beam_height(ranges, *args, useTopo=True, **kwargs):
        topo_calls.append(useTopo)
        return ranges * 10

    monkeypatch.setattr(plotSpectra, "beamHeightWithRadarHeight", fake_beam_height)
    moment, spectrum = products
    case = create_case("frxx", moment.parent, momentdir=moment.parent, spectradir=spectrum.parent)
    assert case.moment_files[2] is None
    assert case.spectra_files[1] is None
    moment_state = windows(moment.parent, backend="frxx", case=case.track("moments"))
    spectra_state = windows(spectrum.parent, backend="frxx", case=case.track("spectra"))
    moment_state.file_manager.sync_position()

    assert spectra_state.use_topo is False
    assert topo_calls and all(v is False for v in topo_calls)
    spectra_state.main_window._run_command(":terrain")
    assert spectra_state.use_topo is True
    assert "Terrain on" in spectra_state.main_window.shell.output.toPlainText()
    assert topo_calls[-1] is True
    spectra_state.main_window._run_command(":terrain")
    assert spectra_state.use_topo is False
    assert "Terrain off" in spectra_state.main_window.shell.output.toPlainText()
    assert topo_calls[-1] is False

    assert spectra_state.layout == "1x1"
    assert [panel.product.registered_name for panel in spectra_state.panels] == [
        "PSDH", "SNRH", "SZDR", "SRHOHV",
    ]
    panel = spectra_state.panels[0]
    assert spectra_state.scan_data.ray == 0
    assert panel.grid is None
    np.testing.assert_array_equal(panel.displayed_data, 1)

    spectra_clicks = []
    spectra_state.panel_double_clicked.connect(spectra_clicks.append)
    panel.double_click_handler(SimpleNamespace(
        dblclick=True,
        inaxes=panel.ax,
        xdata=float(spectra_state.scan_data.doppler[1]),
        ydata=float(spectra_state.scan_data.rkm[2]),
        button=1,
        key=None,
        modifiers=(),
    ))
    assert len(spectra_clicks) == 1
    assert spectra_clicks[0]["i_r"] == 2
    assert spectra_clicks[0]["i_v"] == 1
    assert spectra_clicks[0]["gatewidth"] > 0

    doppler_limits = panel.ax.get_xlim()
    viewport = spectra_state.range_window
    router = spectra_state.main_window.key_router
    viewport.scroll(SimpleNamespace(inaxes=panel.ax, step=2))
    assert (viewport.first, viewport.stop) == (1, 4)
    assert router.handle(SimpleNamespace(key=lambda: Qt.Key.Key_Up))
    assert (viewport.first, viewport.stop) == (2, 5)
    assert panel.ax.get_xlim() == doppler_limits
    viewport.scroll(SimpleNamespace(inaxes=panel.ax, step=-2))
    assert (viewport.first, viewport.stop) == (0, 5)
    assert router.handle(SimpleNamespace(key=lambda: Qt.Key.Key_Right))
    assert spectra_state.scan_data.ray == 1
    np.testing.assert_array_equal(panel.displayed_data, 2)

    for key, product in (("S", "SNRH"), ("R", "SRHOHV"), ("D", "SZDR"), ("P", "PSDH")):
        assert router.handle(SimpleNamespace(key=lambda: ord(key)))
        assert panel.product.registered_name == product

    moment_state.main_window._run_command(":n 1")
    assert spectra_state.scan_data is None
    assert spectra_state.main_window.panel_grid.panels[0].canvas is None
    moment_state.main_window._run_command(":n 0")
    assert spectra_state.scan_data.ray == 0
    assert spectra_state.main_window.panel_grid.panels[0].canvas is not None


def test_navigation_only_refreshes_when_position_changes(products, windows):
    moment, _ = products
    state = windows(moment.parent, backend="frxx")
    window = state.main_window
    changes = []
    state.scan_changed.connect(lambda: changes.append(state.case.current_file))

    window._run_command(":+ 10")
    assert state.case.current_file != moment
    assert changes == [state.case.current_file]
    assert "Navigation halted at the end" in window.shell.output.toPlainText()

    changes.clear()
    current = state.scan_data
    for command in (":+", ":end", ":+ 0"):
        window._run_command(command)
    assert changes == []
    assert state.scan_data is current

    window._run_command(":begin")
    window._run_command(":begin")
    assert changes == [moment]


def test_native_moment_write_saves_mask(products, windows):
    from frxxv.config import USER_CONFIG

    moment, _ = products
    state = windows(moment.parent, backend="frxx")
    window = state.main_window
    excluded = np.zeros((4, 5), dtype=bool)
    excluded[1, 2] = True
    window.interactions.masks.set_flag(masks.SNRH_THRESHOLD, excluded)
    window._run_command(":w")

    output = moment.parent / USER_CONFIG.user_config["outdir"] / moment.name
    assert output.is_file(), window.shell.output.toPlainText()
    reopened = frxxDataFromFile(output)
    with reopened.ds:
        np.testing.assert_array_equal(reopened.mask, masks.flag_where(excluded, masks.SNRH_THRESHOLD))
        np.testing.assert_array_equal(reopened.ds["DBZ"].values, np.ones((4, 5)))


def test_config_exports_spectra_defaults(app, capsys):
    from frxxv.args import handle_config_action, parse_args

    assert handle_config_action(parse_args(["--dumpconfig"]))
    config = json.loads(capsys.readouterr().out)
    assert config["SPECTA_DEFAULT_LAYOUT"] == "1x1"
    assert config["spectra_initial_products"] == ["PSDH", "SNRH", "SZDR", "SRHOHV"]
    assert set(config["spectra_products"]["PSDH"]) == set(config["products"]["DBZ"])


def test_ppi_polar_artist_and_double_click_payload(products, windows):
    from frxx.viz.polar import PolarSweepArtist

    moment, _ = products
    state = windows(moment.parent, backend="frxx")
    panel = state.panels[0]
    assert isinstance(panel.plot, PolarSweepArtist)
    assert panel.grid is None

    clicks = []
    state.panel_double_clicked.connect(clicks.append)
    x_c, y_c = panel.plot.gate_center_xy(1, 2)
    panel.double_click_handler(SimpleNamespace(
        dblclick=True,
        inaxes=panel.ax,
        xdata=x_c,
        ydata=y_c,
        button=1,
        key=None,
        modifiers=(),
    ))
    assert len(clicks) == 1
    assert clicks[0]["i_theta"] == 1
    assert clicks[0]["i_r"] == 2
    assert clicks[0]["gatewidth"] > 0
    assert "theta_gatewidth" not in clicks[0]


@pytest.mark.parametrize("backend", ["auto", "cfradial"])
def test_missing_pyart_reports_optional_dependency(tmp_path, app, monkeypatch, backend):
    from frxxv import app as viewer
    from frxxv.ingest.registry import create_case

    monkeypatch.setitem(sys.modules, "pyart", None)
    monkeypatch.setattr(viewer, "create_application", lambda _: app)
    assert create_case("cfradial", tmp_path).files == []
    with pytest.raises(NotImplementedError, match="pyart backend is not implemented"):
        create_case("pyart", tmp_path)

    (tmp_path / "cfrad.test.nc").touch()
    with pytest.raises(SystemExit, match=r"ModuleNotFoundError: .*frxx-view\[pyart\]"):
        viewer.main(["-d", str(tmp_path), "-b", backend])


def test_native_backend_opens_files_without_pyart(products, windows, monkeypatch):
    from frxxv.ingest.registry import select_backend

    monkeypatch.setitem(sys.modules, "pyart", None)
    moment, _ = products
    backend = select_backend(moment.parent, "auto")
    state = windows(moment.parent, backend=backend)
    assert state.scan_data.filename == moment


def test_cfradial_window_and_scoped_help(tmp_path, windows):
    pyart = pytest.importorskip("pyart")

    from frxxv.shell import help
    from frxxv.shell.moments import COMMANDS
    from frxxv.shell.shell import FRAME_COMMANDS

    radar = pyart.testing.make_empty_ppi_radar(5, 4, 1)
    radar.add_field("reflectivity", {"data": np.ones((4, 5)), "units": "dBZ"})
    radar.instrument_parameters = {
        "nyquist_velocity": {"data": np.full(4, 15.0)},
        "pulse_width": {"data": np.full(4, 1e-6)},
        "prt": {"data": np.full(4, 1e-3)},
    }
    pyart.io.write_cfradial(str(tmp_path / "cfrad.test.nc"), radar)
    state = windows(tmp_path)
    window = state.main_window

    assert help.available_commands("moments") == FRAME_COMMANDS.union(COMMANDS)
    assert "resolvemoments" not in help.available_commands("moments")
    assert len(window.panel_grid.panels) == 4
    assert window.panel_grid.panels[0].canvas is not None
    assert window.panel_grid.panels[0].toolbar is not None
    window._set_layout("2x2")
    assert all(panel.isVisible() for panel in window.panel_grid.panels)
    window._set_layout("1x1")
    assert sum(panel.isVisible() for panel in window.panel_grid.panels) == 1
    window._run_command(":help")
    assert "Navigation:" in window.shell.output.toPlainText()
    assert ":displaymask" in window.shell.output.toPlainText()
    window._run_command(":help pulsewidth")
    assert ":pulsewidth" in window.shell.output.toPlainText()


def test_displaymask_uses_plotted_rotation_and_restores_on_scan_change(products, windows):
    moment, _ = products
    overscan = moment.with_name("cfrad.frxxM.overscan.nc")
    sweep = frxxDataFromFile(moment)
    flags = np.zeros((4, 5), dtype=np.uint64)
    flags[1, 2] = masks.SNRH_THRESHOLD
    flags[3] = masks.SNRV_THRESHOLD
    with sweep.ds:
        sweep.setAzimuth(np.array([0, 120, 240, 0], dtype=np.float32))
        sweep.setMask(flags, "")
        sweep.save(overscan)

    state = windows(moment.parent, backend="frxx")
    state.file_manager.load_file(state.case.files.index(overscan))
    window = state.main_window
    panel = state.panels[0]
    assert panel.displayed_data.shape == (3, 5)
    np.testing.assert_array_equal(window.interactions.masks.mask, flags)

    window._run_command(":displaymask")
    artist = panel.plot
    np.testing.assert_array_equal(np.ma.getmaskarray(artist.get_array()), flags[:3] != 0)
    window._run_command(":displaymask")
    assert not np.ma.getmaskarray(artist.get_array()).any()

    window._run_command(":displaymask")
    state.file_manager.load_file(state.case.files.index(moment))
    # For frxx cases, :displaymask stays enabled across sweep/file changes
    assert window.interactions.get("mask") is not None
    assert not np.ma.getmaskarray(panel.plot.get_array()).any()
    assert panel.plot.get_array().shape == (4, 5)
    assert "Unsaved mask" not in window.shell.output.toPlainText()

    # Switching back to overscan automatically reapplies its built-in mask
    state.file_manager.load_file(state.case.files.index(overscan))
    np.testing.assert_array_equal(np.ma.getmaskarray(panel.plot.get_array()), flags[:3] != 0)

    # Unsaved mask edits emit a yellow warning when changing data
    window.interactions.masks.set_flag(masks.OUTSIDE_BND, np.ones((4, 5), dtype=bool))
    state.file_manager.load_file(state.case.files.index(moment))
    assert "Unsaved mask changes were lost on data change" in window.shell.output.toPlainText()


def test_mask_undo_keeps_viewer_flags_and_write_combines_sweeps(products, windows):
    from frxxv.config import USER_CONFIG

    moment, _ = products
    source = frxxDataFromFile(moment)
    with source.ds:
        initial = np.zeros((4, 5), dtype=np.uint64)
        initial[0, 0] = masks.IQ_INVALID | (1 << 63)
        initial[2, 2] = masks.OUTSIDE_BND
        source.setMask(initial, "")
        snr = np.tile(np.arange(5, dtype=np.float32), (4, 1))
        source.addDataField("SNRH", snr, {"units": "dB"}, {})
        source.addDataField("SNRV", snr, {"units": "dB"}, {})
        source.ds = source.ds.isel(sweep=[0, 0]).assign_coords(sweep=[0, 1])
        source.ds["sweep_number"].data = np.array([0, 1], dtype=np.int32)
        source.ds["sweep_start_ray_index"].data = np.array([0, 2], dtype=np.int32)
        source.ds["sweep_end_ray_index"].data = np.array([1, 3], dtype=np.int32)
        source.save(moment)

    state = windows(moment.parent, backend="frxx")
    window = state.main_window
    controller = window.interactions.masks
    boundary = np.zeros((2, 5), dtype=bool)
    boundary[1, 4] = True
    window._run_command(":bnd")
    window.interactions.get("boundary").closed = True
    controller.set_flag(masks.OUTSIDE_BND, boundary)
    assert not window.edit_manager.active

    window._run_command(":displaymask OUTSIDE_BND")
    assert window.interactions.get("mask").bits == masks.OUTSIDE_BND
    window._run_command(":displaymask")
    assert window.interactions.get("mask") is None
    for invalid in (":maskbyval DBZ < 2", ":maskbyval SNRH <= 2", ":maskbyval SNRH < x",
                    ":maskbyval SNRH <"):
        window._run_command(invalid)
    assert not window.edit_manager.active

    window._run_command(":maskbyval snrh < 2")
    history = window.edit_manager.history("mask")
    assert len(history) == 1
    assert history[0].dtype == np.uint32
    assert history[0][0, 0] == masks.IQ_INVALID | masks.SNRH_THRESHOLD
    assert "mask" not in window.product_manager.available_products()

    window._run_command(":undo mask")
    assert controller.mask[1, 4] == masks.OUTSIDE_BND
    assert controller.mask[0, 0] == initial[0, 0]
    window._run_command(":redo mask")
    assert controller.mask[0, 0] == initial[0, 0] | np.uint64(masks.SNRH_THRESHOLD)
    window._run_command(":bnd")
    window._run_command(":undo mask")
    window._run_command(":redo mask")
    assert not np.any(masks.hidden(controller.mask, masks.OUTSIDE_BND))
    assert len(window.edit_manager.history("mask")) == 1

    window._run_command(":+")
    assert state.scan_data.sweep == 1
    window._run_command(":maskbyval SNRV > 2")
    window._run_command(":rmedits mask")
    np.testing.assert_array_equal(controller.mask, initial[2:])
    window._run_command(":maskbyval SNRV > 2")
    controller.set_flag(masks.OUTSIDE_BND, boundary)
    window._run_command(":w")

    expected = initial.copy()
    expected[:2] |= masks.flag_where(snr[:2] < 2, masks.SNRH_THRESHOLD)
    expected[2:] &= np.uint64(masks.ALL_BITS ^ masks.OUTSIDE_BND)
    expected[2:] |= masks.flag_where(snr[2:] > 2, masks.SNRV_THRESHOLD)
    expected[2:] |= masks.flag_where(boundary, masks.OUTSIDE_BND)
    filename = moment.parent / USER_CONFIG.user_config["outdir"] / moment.name
    assert filename.is_file(), window.shell.output.toPlainText()
    saved = frxxDataFromFile(filename)
    with saved.ds:
        assert saved.mask.dtype == np.uint64
        np.testing.assert_array_equal(saved.mask, expected)


def test_qciq_sweep_editor_emits_and_reloads_tab_indented_json(tmp_path, app):
    from frxx.utils.pathUtils import pathToJson
    from frxxv.plotting.pointing import PulseAngles
    from frxxv.shell.qc import Marker, SweepEditor
    from frxxv.shell.shell import ParsedCommand
    from frxxv.state import WindowState

    f1 = tmp_path / "frxxIQ.001.nc"
    f2 = tmp_path / "frxxIQ.002.nc"
    f1.touch()
    f2.touch()
    blocks = [
        PulseAngles(0, np.arange(5, dtype=np.float32), np.ones(5, dtype=np.float32), f1),
        PulseAngles(5, np.arange(5, dtype=np.float32), np.ones(5, dtype=np.float32), f2),
    ]
    state = WindowState(tmp_path, fixed_layout="1x1", parent=app)
    messages = []
    closed = []
    output = SimpleNamespace(emit=lambda text, level: messages.append((text, level)))
    editor = SweepEditor(blocks, state.plot_controller, output, lambda: closed.append(True), source_dir=tmp_path)

    editor.markers = [
        Marker(0, "start"),
        Marker(2, "bad", 0),
        Marker(3, "bad", 0),
        Marker(6, "volume"),
        Marker(8, "end"),
    ]
    editor.execute(state, None, output, ParsedCommand("write", (), "write"))

    assert closed == [True]
    assert editor.qc_json is not None
    assert '\n\t"version": "1.0"' in editor.qc_json
    plan = json.loads(editor.qc_json)
    assert plan == {
        "version": "1.0",
        "source_dir": pathToJson(tmp_path.resolve()),
        "files": [
            {"path": "frxxIQ.001.nc", "pulses": 5},
            {"path": "frxxIQ.002.nc", "pulses": 5},
        ],
        "sweeps": [
            {
                "volume": 0,
                "sweep": 0,
                "fragments": [
                    {"file": 0, "pulses": [0, 1]},
                    {"file": 0, "pulses": [4, 4]},
                    {"file": 1, "pulses": [0, 0]},
                ],
            },
            {
                "volume": 1,
                "sweep": 0,
                "fragments": [
                    {"file": 1, "pulses": [1, 3]},
                ],
            },
        ],
    }

    # Reload into a fresh editor and verify markers & round-trip JSON match
    reloaded = SweepEditor(blocks, state.plot_controller, output, lambda: None, source_dir=tmp_path)
    reloaded.load_plan(editor.qc_json)
    assert reloaded.markers == editor.markers
    assert reloaded.build_plan_json() == editor.qc_json


def test_spectra_range_window_vertical_drag_and_grid_snap():
    from types import SimpleNamespace
    from matplotlib.backend_bases import MouseButton
    from frxxv.plotting.spectra import RangeWindow

    class _FakeShared:
        def get_siblings(self, ax):
            return [ax]

    class _FakeAx:
        def __init__(self):
            self.bbox = SimpleNamespace(height=100.0)
            self.ylim = None

        def get_shared_x_axes(self):
            return _FakeShared()

        def set_ylim(self, limits):
            self.ylim = limits

    ax = _FakeAx()
    canvas = SimpleNamespace(draw_idle=lambda: None)
    panel = SimpleNamespace(ax=ax, fig=SimpleNamespace(canvas=canvas), cb=None)
    rw = RangeWindow(SimpleNamespace(panels=[panel]))
    # 10 uniform gates centered at 0.5..9.5 -> edges 0.0..10.0
    rw.prepare(np.arange(10, dtype=np.float64) + 0.5)
    assert rw.limits == (0.0, 10.0)

    # Zoom in 4 ticks -> 6 gates wide: edges [2.0, 8.0] (first=2, stop=8)
    rw.scroll(SimpleNamespace(inaxes=ax, step=4))
    assert (rw.first, rw.stop) == (2, 8)
    assert rw.limits == (2.0, 8.0)

    # Drag vertically by a partial pixel: mouse down by 10 px -> +0.6 gates -> (2.6, 8.6)
    rw._start_pan(SimpleNamespace(button=MouseButton.LEFT, dblclick=False, inaxes=ax, y=50.0))
    rw._pan(SimpleNamespace(buttons={MouseButton.LEFT}, y=40.0))
    rw._end_pan(SimpleNamespace(button=MouseButton.LEFT))
    assert np.allclose(rw.limits, (2.6, 8.6))
    assert np.allclose(ax.ylim, (2.6, 8.6))

    # Up arrow from partial pixel 2.6 snaps up to 3.0..9.0
    rw.shift(1)
    assert (rw.first, rw.stop) == (3, 9)
    assert rw.limits == (3.0, 9.0)

    # Drag again to partial pixel (2.6, 8.6), then Down arrow snaps down to 2.0..8.0
    rw._start_pan(SimpleNamespace(button=MouseButton.LEFT, dblclick=False, inaxes=ax, y=50.0))
    rw._pan(SimpleNamespace(buttons={MouseButton.LEFT}, y=50.0 + (0.4 / 6.0) * 100.0))
    rw._end_pan(SimpleNamespace(button=MouseButton.LEFT))
    assert np.allclose(rw.limits, (2.6, 8.6))
    rw.shift(-1)
    assert (rw.first, rw.stop) == (2, 8)
    assert rw.limits == (2.0, 8.0)

    # Regular Down arrow from aligned grid steps by 1 gate -> (1, 7)
    rw.shift(-1)
    assert (rw.first, rw.stop) == (1, 7)

    # Drag to partial pixel (2.7, 8.7), then scroll in 1 tick:
    # snaps to nearest (3, 9) BEFORE scrolling in 1 tick -> (3, 8)
    rw._start_pan(SimpleNamespace(button=MouseButton.LEFT, dblclick=False, inaxes=ax, y=50.0))
    rw._pan(SimpleNamespace(buttons={MouseButton.LEFT}, y=50.0 - (1.7 / 6.0) * 100.0))
    rw._end_pan(SimpleNamespace(button=MouseButton.LEFT))
    assert np.allclose(rw.limits, (2.7, 8.7))
    rw.scroll(SimpleNamespace(inaxes=ax, step=1))
    assert (rw.first, rw.stop) == (3, 8)
    assert rw.limits == (3.0, 8.0)


