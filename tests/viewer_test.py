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


def _write_product(path, kind, dependency_path=None, *, azimuth=None, elevation=None, scan_mode="ppi", folds=None):
    data = moments() if kind == "moments" else spectra()
    coordinates = np.ones(4, dtype=np.float32)
    data.setInstrument("RaXPol", "OU", "Test")
    data.setVolume()
    data.setTime(np.arange(1.0, 5.0), 1.0, 4.0)
    data.setSweep()
    data.setRange(np.array([15, 45, 75, 105, 135], dtype=np.float32), True)
    data.setPosition(35, -97, 300)
    data.setScanningStrategy("ppi", 1)
    if scan_mode == "rhi":
        data.ds["sweep_mode"].values[0] = b"rhi".ljust(32)
        data.ds["fixed_angle"].attrs["units"] = "azimuth degrees"
    data.setAzimuth(np.arange(4, dtype=np.float32) if azimuth is None else np.asarray(azimuth, dtype=np.float32))
    data.setElevation(coordinates if elevation is None else np.asarray(elevation, dtype=np.float32))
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
    if folds is not None:
        data.addDataField("FRXXSDA", folds, {}, {})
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
    opened_spectra = case.window_manager.open_window("spectra")
    assert opened_spectra.scan_data.filename == spectrum
    opened_spectra.main_window.close()

    case = create_case("frxx", spectrum.parent)
    assert case.moment_files is None
    assert case.resolve(spectrum, "PSDH", "moments") == 1
    assert case.moment_files == [moment, None]


@pytest.mark.parametrize("flag", ["-m", "-s"])
def test_directory_flags_imply_frxx_and_scan_the_working_directory(products, monkeypatch, flag):
    from frxxv.args import parse_args
    from frxxv.ingest.registry import create_case

    moment, spectrum = products
    cwd, other = (spectrum.parent, moment.parent) if flag == "-m" else (moment.parent, spectrum.parent)
    monkeypatch.chdir(cwd)
    args = parse_args([flag, f"../{other.name}"])
    assert args.backend == "frxx"
    case = create_case(args.backend, args.directory, momentdir=args.momentdir, spectradir=args.spectradir)
    assert case.moment_files == [moment, moment.with_name("cfrad.frxxM.b.nc"), None]
    assert case.spectra_files == [spectrum, None, spectrum.with_name("frxxS.c.nc")]


def test_resolve_prefers_field_then_accepts_relative_directory(products, windows, monkeypatch):
    from frxxv.ingest.registry import create_case

    moment, spectrum = products
    monkeypatch.chdir(spectrum.parent)
    collision = spectrum.parent / "PSDH"
    collision.mkdir()
    _write_product(collision / moment.name, "moments")
    replacement = spectrum.parent.parent / "other moments"
    replacement.mkdir()
    _write_product(replacement / moment.name, "moments")
    _write_product(replacement / "cfrad.frxxM.0.nc", "moments")
    case = create_case("frxx", spectrum.parent)
    source = windows(spectrum.parent, backend="frxx", case=case.track("spectra"))
    source_window = source.main_window

    source_window._run_command(":resolvemoments PSDH")
    target = case.window_manager.open_window("moments")
    assert target.scan_data.filename == moment
    source_window._run_command(':resolvemoments "../other moments"')
    assert case.keys == ["0.nc", "a.nc", "c.nc"]
    assert source.case.current == target.case.current == 1
    assert source.scan_data.filename == spectrum
    assert target.scan_data.filename == replacement / moment.name
    assert target.plot_controller.overlays
    target.main_window._run_command(":resolvespectra .")
    assert source.scan_data.filename == spectrum
    target.main_window.close()


def test_linked_windows_reject_sweeps_with_different_angles(products, windows):
    from frxxv.ingest.registry import create_case

    moment, spectrum = products
    _write_product(spectrum.with_name("frxxS.b.nc"), "spectra", elevation=[1, 1, 1.15, 1])
    _write_product(moment.with_name("cfrad.frxxM.c.nc"), "moments", azimuth=[0, 1, 2.15, 3])
    _write_product(spectrum, "spectra", azimuth=[359.9, 1.05, 2, 3], elevation=[1.1] * 4)
    case = create_case("frxx", moment.parent, momentdir=moment.parent, spectradir=spectrum.parent)
    moments_state = windows(moment.parent, backend="frxx", case=case.track("moments"))
    spectra_state = windows(spectrum.parent, backend="frxx", case=case.track("spectra"))
    moments_state.file_manager.sync_position()
    assert spectra_state.scan_data.filename == spectrum
    assert moments_state.plot_controller.overlays

    moments_state.main_window._run_command(":n 1")
    assert spectra_state.case.current_file.name == "frxxS.b.nc"
    assert spectra_state.scan_data is None
    assert spectra_state.main_window.info_bar.instrument_name_label.text() == "No matching sweep"
    assert spectra_state.main_window.panel_grid.panels[0].canvas is None
    assert not moments_state.plot_controller.overlays

    spectra_state.main_window._run_command(":n 2")
    assert spectra_state.scan_data.filename.name == "frxxS.c.nc"
    assert moments_state.case.current_file.name == "cfrad.frxxM.c.nc"
    assert moments_state.scan_data is None
    assert moments_state.main_window.info_bar.instrument_name_label.text() == "No matching sweep"

    moments_state.main_window._run_command(":n 0")
    assert spectra_state.scan_data.filename == spectrum
    assert moments_state.plot_controller.overlays


@pytest.mark.parametrize(
    "mode,azimuths,elevations,sector_ray",
    [
        ("ppi", [[350, 359, 0, 1], [3, 4, 5, 6], [356, 357, 358, 359]], [[1] * 4] * 3, 0),
        ("rhi", [[10, 20, 30, 40], [20, 21, 22, 23], [20, 21, 22, 23]],
         [[1, 20, 30, 40], [55, 50, 45, 40], [3, 6, 12, 20]], 3),
    ],
)
def test_spectra_preserves_pointing_across_shifted_sectors(tmp_path, windows, mode, azimuths, elevations, sector_ray):
    for index, (azimuth, elevation) in enumerate(zip(azimuths, elevations)):
        _write_product(tmp_path / f"frxxS.{index}.nc", "spectra",
                       azimuth=azimuth, elevation=elevation, scan_mode=mode)
    state = windows(tmp_path, backend="frxx")
    run = state.main_window._run_command
    assert state.scan_mode == state.case.shared.scan_mode == mode
    run(":na 1")
    target = state.spectra_target
    assert target == (azimuths[0][1], elevations[0][1])
    run(":+")
    assert state.scan_data.ray == sector_ray
    assert state.spectra_target == target
    run(":+")
    assert state.scan_data.ray == 3
    assert state.spectra_target == target
    run(":na 0")
    assert state.spectra_target == (azimuths[2][0], elevations[2][0])


def test_spectra_edit_history_is_keyed_by_ray(products, windows):
    from frxxv.controllers.edit_manager import EditManager

    _, spectrum = products
    state = windows(spectrum.parent, backend="frxx")
    window = state.main_window
    edits = window.edit_manager
    shape = state.scan_data["PSDH"].shape
    definition = {
        "data": np.full(shape, 10.0),
        "attrs": {"units": "dB"},
        "encoding": {"dtype": "float32"},
        "dims": ("range", "doppler"),
    }
    edits.record_new_product("corrected", definition)
    edits.record_edit("corrected", np.full(shape, 11.0))
    edits.record_edit("PSDH", np.full(shape, 12.0))

    state.file_manager.step_radial(1)
    assert "corrected" not in window.product_manager.available_products()
    assert edits.history("PSDH") == ()
    np.testing.assert_array_equal(window.product_manager.resolve_raw("PSDH")[1], 2)
    edits.record_edit("PSDH", np.full(shape, 13.0))
    assert edits.undo("PSDH")
    assert edits.current_entry("PSDH") == (False, None)
    assert edits.redo("PSDH")
    np.testing.assert_array_equal(edits.field(state.scan_data, "PSDH"), 13)
    assert set(edits.edit_history[0]) == {
        "corrected_spectraRay[0]", "PSDH_spectraRay[0]", "PSDH_spectraRay[1]",
    }

    state.file_manager.step_radial(-1)
    window.edit_manager = edits = EditManager(window)
    assert set(edits.product_names()) == {"corrected", "PSDH"}
    np.testing.assert_array_equal(edits.latest("PSDH"), 12)
    corrected = window.product_manager.full_product("corrected")[1]
    np.testing.assert_array_equal(corrected["data"], 11)
    for metadata in ("attrs", "encoding", "dims"):
        assert corrected[metadata] == definition[metadata]
    assert edits.remove_history("psdh") == "PSDH"
    assert edits.current_entry("PSDH") == (False, None)
    state.file_manager.step_radial(1)
    np.testing.assert_array_equal(edits.latest("PSDH"), 13)


def test_spectra_unfold_sets_fold_counts_and_updates_contours(products, windows):
    from netCDF4 import Dataset

    _, spectrum = products
    source = [np.zeros((5, 4), dtype=np.int8) for _ in range(4)]
    source[0][0, -1] = -1
    source[1][1, -1] = 1
    _write_product(spectrum, "spectra", folds=source)
    with Dataset(spectrum) as dataset:
        field = dataset["FRXXSDA"]
        assert field.dtype == np.int8
        assert field._FillValue == 0
        assert field.units == "unitless"
        assert field.long_name == "spectral_dealiasing_fold_count"

    state = windows(spectrum.parent, backend="frxx")
    window = state.main_window
    run = window._run_command
    plots = state.plot_controller
    panel = state.panels[0]
    assert panel.cb.ax.get_zorder() == 100
    assert any(text.get_text() == "PSDH" and text.get_zorder() == 100 for text in panel.ax.texts)

    def contours():
        return {overlay.style["levels"][0]: overlay.style for overlay in plots.overlays if overlay.kind == "contour"}

    run(":u 1")
    assert not window.edit_manager.active
    run(":sda")
    assert set(contours()) == {-0.5}
    run(":bnd")
    velocity, ranges = state.scan_data.doppler, state.scan_data.rkm
    for x, y in ((velocity[0], ranges[1]), (velocity[1], ranges[1]),
                 (velocity[1], ranges[3]), (velocity[0], ranges[3])):
        state.panel_double_clicked.emit({
            "button": 1, "x_center": x, "y_center": y, "gatewidth": ranges[1] - ranges[0],
        })
    state.panel_double_clicked.emit({"button": 1, "modifiers": ("shift",), "panel_number": 0})
    selected = window.interactions.masks.boundary_selection
    assert selected.any() and not selected[0, -1]

    original_figure = panel.fig
    run(":unfold 3")
    edits = window.edit_manager
    folds = edits.latest("FRXXSDA")["data"]
    assert folds.dtype == np.int8
    np.testing.assert_array_equal(folds[~selected], source[0][~selected])
    np.testing.assert_array_equal(folds[selected], 3)
    styles = contours()
    assert set(styles) == {-0.5, 0.5, 1.5, 2.5}
    assert [styles[level]["linewidths"] for level in (0.5, 1.5, 2.5)] == [1.2, 1.1, 1.0]
    assert [styles[level]["colors"] for level in (0.5, 1.5, 2.5)] == [["violet"], ["indigo"], ["blue"]]
    assert 10 <= styles[0.5]["zorder"] < styles[1.5]["zorder"] < styles[2.5]["zorder"] < 20
    assert panel.fig is original_figure
    run(":u 3")
    assert len(edits.history("FRXXSDA")) == 1
    run(":u -2")
    np.testing.assert_array_equal(edits.latest("FRXXSDA")[selected], -2)
    assert set(contours()) == {-1.5, -0.5}
    run(":u 0")
    np.testing.assert_array_equal(edits.latest("FRXXSDA"), source[0])
    assert set(contours()) == {-0.5}
    state.file_manager.step_radial(1)
    assert edits.history("FRXXSDA") == ()
    assert set(contours()) == {0.5}
    run(":showdealias")
    assert not contours()


def test_spectra_display_unfolds_pixels_and_fits_visible_panels(products, windows):
    _, spectrum = products
    folds = [np.zeros((5, 4), dtype=np.int8) for _ in range(4)]
    folds[0][0, 0], folds[0][0, -1], folds[0][2, 2] = -1, 2, 3
    _write_product(spectrum, "spectra", folds=folds)
    data = frxxDataFromFile(spectrum)
    with data.ds:
        # Only the second product has data at the highest fold.
        data.ds["PSDH"].load().values[2, 2] = np.nan
        data.save(spectrum)

    state = windows(spectrum.parent, backend="frxx")
    window = state.main_window
    power = state.panels[0]
    _, second = state.panels[:2]
    source = state.scan_data
    velocity = source.doppler
    nyquist = abs(float(source.va[source.ray]))
    half_bin = nyquist / len(velocity)
    left = velocity[0] - 2 * nyquist - half_bin
    right = velocity[-1] + 4 * nyquist + half_bin

    def limits(panel, lower, upper):
        np.testing.assert_allclose(panel.ax.get_xlim(), (lower, upper + 0.125 * (upper - lower)))

    limits(power, left, right)
    native_start = -power.first_velocity_bin
    assert power.displayed_data[0, 0] == 1
    assert power.displayed_data[0, -1] == 1
    assert np.isnan(power.displayed_data[0, native_start])
    assert np.isnan(power.displayed_data[0, native_start + len(velocity) - 1])

    second.product = window.product_manager.select_registered("SZDR")
    state.layout = "2x1"
    union_right = velocity[2] + 6 * nyquist + half_bin
    limits(power, left, union_right)
    limits(second, left, union_right)
    state.layout = "1x1"
    limits(power, left, right)

    excluded = np.zeros((5, 4), dtype=bool)
    excluded[0, -1] = True
    window.interactions.masks.set_flag(masks.OUTSIDE_BND, excluded)
    window._run_command(":displaymask OUTSIDE_BND")
    assert np.ma.getmaskarray(power.plot.get_array())[0, -1]
    limits(power, left, nyquist)
    window._run_command(":displaymask")
    limits(power, left, right)

    clicks = []
    state.panel_double_clicked.connect(clicks.append)
    power.double_click_handler(SimpleNamespace(
        dblclick=True, inaxes=power.ax, xdata=velocity[-1] + 4 * nyquist,
        ydata=float(source.rkm[0]), button=1, key=None,
    ))
    assert clicks[-1]["v_center"] == pytest.approx(velocity[-1] + 4 * nyquist)
    assert clicks[-1]["value"] == 1

    window._run_command(":sda")
    limits(power, -1.2 * nyquist, 1.2 * nyquist)
    np.testing.assert_array_equal(power.spectra_velocity, velocity)
    np.testing.assert_array_equal(power.displayed_data, source["PSDH"])
    window._run_command(":showdealias")
    limits(power, left, right)

    # Editing a shifted pixel uses its original bin in the correction field.
    window._run_command(":bnd")
    for x, y in ((power.spectra_velocity[-2], source.rkm[0]),
                 (power.spectra_velocity[-1], source.rkm[0]),
                 (power.spectra_velocity[-1], source.rkm[1]),
                 (power.spectra_velocity[-2], source.rkm[1])):
        state.panel_double_clicked.emit({
            "button": 1, "x_center": x, "y_center": y, "gatewidth": source.rkm[1] - source.rkm[0],
        })
    state.panel_double_clicked.emit({"button": 1, "modifiers": ("shift",), "panel_number": 0})
    window._run_command(":u 0")
    assert window.edit_manager.latest("FRXXSDA")["data"][0, -1] == 0
    assert power.displayed_data[0, -1] == 1
    limits(power, left, nyquist)
    state.file_manager.step_radial(1)
    limits(power, -nyquist, nyquist)


def test_spectra_xlim_override_and_auto_follow_active_view(products, windows):
    _, spectrum = products
    state = windows(spectrum.parent, backend="frxx")
    window = state.main_window
    run = window._run_command
    state.layout = "1x2"

    def check_limits(left, right):
        for panel in state.panels[:2]:
            assert panel.ax.get_xlim() == pytest.approx((left, right + 0.125 * (right - left)))

    run(":sda")
    nyquist = abs(float(state.scan_data.va[state.scan_data.ray]))
    check_limits(-1.2 * nyquist, 1.2 * nyquist)
    run(":xlim -10 8")
    check_limits(-10, 8)
    run(":xlim 9 8")
    run(":xlim -inf 8")
    assert window.shell.output.toPlainText().count("LEFT < RIGHT") == 2
    check_limits(-10, 8)
    run(":+a")
    check_limits(-10, 8)

    run(":xlim auto")
    assert state.show_spectra_dealias
    nyquist = abs(float(state.scan_data.va[state.scan_data.ray]))
    check_limits(-1.2 * nyquist, 1.2 * nyquist)
    run(":xlim -7 9")
    run(":sda")
    check_limits(-7, 9)
    run(":xlim auto")
    check_limits(-nyquist, nyquist)


def test_spectra_boundary_double_clicks_snap_from_dealias_buffer(products, windows):
    from matplotlib.backend_bases import MouseEvent

    _, spectrum = products
    state = windows(spectrum.parent, backend="frxx")
    window = state.main_window
    panel = state.panels[0]
    data = state.scan_data
    nyquist = abs(float(data.va[data.ray]))
    first_range, last_range = data.rkm[[1, 3]]

    window._run_command(":sda")
    window._run_command(":bnd")
    canvas = panel.fig.canvas
    canvas.draw()

    def double_click(velocity, distance, *, modifiers=None):
        x, y = panel.ax.transData.transform((velocity, distance))
        event = MouseEvent("button_press_event", canvas, x, y, button=1,
                           dblclick=True, modifiers=modifiers)
        assert event.inaxes is not panel.ax
        canvas.callbacks.process(event.name, event)

    for velocity, distance in ((-1.05 * nyquist, first_range), (1.05 * nyquist, first_range),
                               (1.05 * nyquist, last_range), (-1.05 * nyquist, last_range)):
        double_click(velocity, distance)

    boundary = window.interactions.get("boundary")
    assert boundary.points == [
        (data.doppler[0], first_range), (data.doppler[-1], first_range),
        (data.doppler[-1], last_range), (data.doppler[0], last_range),
    ]
    assert any(line.get_marker() == "o" and line.get_color() == "red" for line in panel.ax.lines)
    double_click(0, first_range, modifiers={"shift"})
    assert boundary.closed
    assert window.interactions.masks.boundary_selection[1:4].all()


@pytest.mark.parametrize(("mode", "angle_label"), [("ppi", "AZ=2.00°"), ("rhi", "EL=3.00°")])
def test_saved_spectra_bounds_round_trip(products, windows, mode, angle_label):
    _, spectrum = products
    if mode == "rhi":
        _write_product(spectrum, "spectra", scan_mode=mode, elevation=[1, 2, 3, 4])
    state = windows(spectrum.parent, backend="frxx")
    window = state.main_window
    window._run_command(":na 2")
    state.range_window.set_gate_bounds(1, 3)
    saved_limits = state.range_window.limits
    window._run_command(':sb "sample view"')
    path = spectrum.parent / "frxx_saved_spectra.json"
    assert json.loads(path.read_text()) == {
        "version": "1.0",
        "bounds": {"sample view": {
            "filename": spectrum.name, "sweep_index": 0, "n_az": 2, "n_r_start": 1, "n_r_end": 3,
        }},
    }
    window._run_command(":lsb")
    assert f"  sample view\n    {angle_label}\n    range=0.045–0.105 km" in window.shell.output.toPlainText()
    window._run_command(":n 1")
    window._run_command(":na 0")
    state.range_window.set_gate_bounds(0, 4)
    window._run_command(':psb "sample view"')
    assert state.scan_data.filename == spectrum
    assert state.scan_data.ray == 2
    assert state.spectra_target[0] == 2
    assert state.range_window.limits == saved_limits
    assert state.panels[0].ax.get_ylim() == saved_limits

    loaded = state.scan_data
    window._run_command(":na 0")
    state.range_window.set_gate_bounds(0, 4)
    with patch("frxxv.shell.spectra.saved_bounds.Dataset") as open_dataset:
        window._run_command(':psb "sample view"')
    open_dataset.assert_not_called()
    assert state.scan_data is loaded
    assert loaded.ray == 2
    assert state.range_window.limits == saved_limits


def test_saved_spectra_bounds_switch_sweeps_without_reopening_file(products, windows):
    _, spectrum = products
    source = frxxDataFromFile(spectrum)
    with source.ds:
        source.ds = source.ds.isel(sweep=[0, 0]).assign_coords(sweep=[0, 1])
        source.ds["sweep_number"].data = np.array([0, 1], dtype=np.int32)
        source.ds["sweep_start_ray_index"].data = np.array([0, 2], dtype=np.int32)
        source.ds["sweep_end_ray_index"].data = np.array([1, 3], dtype=np.int32)
        source.save(spectrum)

    state = windows(spectrum.parent, backend="frxx")
    run = state.main_window._run_command
    loaded = state.scan_data
    run(":+")
    run(":na 1")
    run(":sb second")
    run(":-")
    assert loaded.sweep == 0

    run(":psb second")
    assert state.scan_data is loaded
    assert (loaded.sweep, loaded.ray) == (1, 1)


def test_spectra_controls_and_paired_navigation(products, windows, monkeypatch):
    from frxx.viz import plotSpectra
    from frxxv.ingest.case_types.frxx_case import FrxxWindowSignals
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
    assert spectra_state.main_window.info_bar.target_angle_label.text() == "N=1, AZ=1.0, EL=1.0"
    np.testing.assert_array_equal(panel.displayed_data, 2)

    run_spectra_command = spectra_state.main_window._run_command
    shell_output = spectra_state.main_window.shell.output
    synchronized_positions = []
    signals = case.window_manager.signals(FrxxWindowSignals)
    signals.sweep_changed.connect(lambda *position: synchronized_positions.append(position))
    run_spectra_command(":na")
    assert "Angle number: 1" in shell_output.toPlainText()
    for command, expected in ((":+a", 2), (":-a2", 0), (":na 2", 2), (":na1", 1)):
        run_spectra_command(command)
        assert spectra_state.scan_data.ray == expected
        np.testing.assert_array_equal(panel.displayed_data, expected + 1)
    run_spectra_command(":+a 10")
    assert spectra_state.scan_data.ray == 3
    assert "halted at the end of the sweep" in shell_output.toPlainText()
    run_spectra_command(":-a 10")
    assert spectra_state.scan_data.ray == 0
    assert "halted at the beginning of the sweep" in shell_output.toPlainText()
    original_figure = panel.fig
    for command in (":-a", ":+a 0", ":na 0", ":na -1", ":na 4", ":+a -1", ":na foo"):
        run_spectra_command(command)
        assert spectra_state.scan_data.ray == 0
        assert panel.fig is original_figure
    assert synchronized_positions == []
    assert moment_state.case.current_file == moment
    assert spectra_state.case.current_file == spectrum
    run_spectra_command(":help +a")
    assert "Usage: :+a [COUNT]" in shell_output.toPlainText()

    for key, product in (("S", "SNRH"), ("R", "SRHOHV"), ("D", "SZDR"), ("P", "PSDH")):
        assert router.handle(SimpleNamespace(key=lambda: ord(key)))
        assert panel.product.registered_name == product

    moment_state.main_window._run_command(":n 1")
    assert spectra_state.scan_data is None
    assert spectra_state.main_window.panel_grid.panels[0].canvas is None
    run_spectra_command(":na")
    assert "No sweep is currently loaded" in shell_output.toPlainText()
    moment_state.main_window._run_command(":n 0")
    assert spectra_state.scan_data.ray == 0
    assert spectra_state.main_window.panel_grid.panels[0].canvas is not None


def test_linked_spectra_overlay_tracks_view_and_window_lifetime(products, windows):
    from matplotlib.backend_bases import MouseButton

    from frxx.viz.polar import ground_arc_distances
    from frxxv.ingest.case_types.frxx_case import FrxxWindowSignals
    from frxxv.ingest.registry import create_case

    moment, spectrum = products
    case = create_case("frxx", spectrum.parent)
    spectra = windows(spectrum.parent, backend="frxx", case=case.track("spectra"))
    manager = case.window_manager
    signals = manager.signals(FrxxWindowSignals)
    views = []
    signals.spectra_view_changed.connect(views.append)
    spectra.main_window._run_command(":na 3")
    assert views[-1].ray == 3
    spectra.main_window._run_command(":resolvemoments PSDH")
    assert case.track("moments").data.filename == moment
    moments = manager.open_window("moments")
    assert spectra.scan_data.ray == 3
    assert moments.main_window.isVisible()
    plots = moments.plot_controller
    original_figure = moments.panels[0].fig

    def check_line(azimuth):
        overlay, = plots.overlays
        assert overlay.style["color"] == "tab:pink"
        expected = ground_arc_distances(np.maximum(spectra.range_window.limits, 0), 1.0)
        np.testing.assert_allclose(overlay.x, expected * np.sin(np.deg2rad(azimuth)))
        np.testing.assert_allclose(overlay.y, expected * np.cos(np.deg2rad(azimuth)))
        assert any(line.get_color() == "tab:pink" for line in moments.panels[0].ax.lines)
        return overlay.identifier

    overlay_id = check_line(3)
    spectra.main_window._run_command(":-a")
    assert check_line(2) == overlay_id
    assert moments.panels[0].fig is original_figure
    viewport = spectra.range_window
    viewport.scroll(SimpleNamespace(inaxes=spectra.panels[0].ax, step=2))
    assert views[-1].range_limits == viewport.limits
    assert check_line(2) == overlay_id
    viewport.shift(1)
    assert check_line(2) == overlay_id
    axes = spectra.panels[0].ax
    before_drag = viewport.limits
    viewport._start_pan(SimpleNamespace(button=MouseButton.LEFT, dblclick=False, inaxes=axes, y=100))
    viewport._pan(SimpleNamespace(buttons={MouseButton.LEFT}, y=100 + axes.bbox.height / 8))
    viewport._end_pan(SimpleNamespace(button=MouseButton.LEFT))
    assert viewport.limits != before_drag
    assert views[-1].range_limits == viewport.limits
    assert check_line(2) == overlay_id
    moments.main_window._run_command(":replot")
    assert moments.panels[0].fig is not original_figure
    assert check_line(2) == overlay_id

    spectra.main_window._run_command(":n 1")
    assert moments.scan_data is None
    assert not plots.overlays
    spectra.main_window._run_command(":n 0")
    check_line(2)
    spectra.main_window.close()
    assert views[-1] is None
    assert not plots.overlays
    assert moments.main_window.isVisible()

    reopened = manager.open_window("spectra", source=moments)
    assert reopened is not spectra
    assert reopened.scan_data.filename == spectrum
    assert plots.overlays
    moments.main_window.close()
    assert reopened.main_window.isVisible()
    reopened.main_window.close()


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


def test_native_moment_savefig_uses_source_name_with_custom_spacing(products, windows):
    from frxxv.config import USER_CONFIG
    from frxxv.shell.savefig import polarGridPlotting

    moment, _ = products
    state = windows(moment.parent, backend="frxx")
    window = state.main_window
    for panel in state.panels:
        if panel.ax is not None:
            panel.ax.set(xlim=(-15, 15), ylim=(-15, 15))

    with (
        patch.object(polarGridPlotting, "azimuthSpiderweb", wraps=polarGridPlotting.azimuthSpiderweb) as spiderweb,
        patch.object(polarGridPlotting, "rangeRings", wraps=polarGridPlotting.rangeRings) as rings,
    ):
        window._run_command(":savefig None 45 5")

    output = moment.parent / USER_CONFIG.user_config["outdir"] / "img" / f"{moment.name}.png"
    assert output.is_file(), window.shell.output.toPlainText()
    assert spiderweb.call_args.kwargs["azint"] == 45
    assert rings.call_args.kwargs["rint"] == 5


def test_spectra_savefig_stitches_visible_panels(products, windows):
    from frxxv.config import USER_CONFIG
    from frxxv.shell import savefig

    _, spectrum = products
    state = windows(spectrum.parent, backend="frxx")
    state.layout = "1x2"
    window = state.main_window
    output = spectrum.parent / USER_CONFIG.user_config["outdir"] / "img"

    with patch.object(savefig, "plotFigAsImg", wraps=savefig.plotFigAsImg) as stitch:
        window._run_command(":savefig None")
    assert (output / f"{spectrum.name}.png").is_file(), window.shell.output.toPlainText()
    assert len(stitch.call_args.args[0]) == 2
    assert stitch.call_args.kwargs == {"marginPx": 1, "srcVertical": True}

    window._run_command(":savefig custom")
    assert (output / "custom.png").is_file(), window.shell.output.toPlainText()
    window._run_command(":savefig extra 45")
    assert "accepts only an optional filename for spectra" in window.shell.output.toPlainText()
    assert not (output / "extra.png").exists()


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


