"""Save and restore named spectra views in the native spectra directory."""

import json
from contextlib import nullcontext
from pathlib import Path
from tempfile import NamedTemporaryFile

from netCDF4 import Dataset

from frxxv.ingest.file_types.frxx import scan_mode_from_chars


FILENAME = "frxx_saved_spectra.json"
VERSION = "1.0"
_INDEX_FIELDS = ("sweep_index", "n_az", "n_r_start", "n_r_end")


def _read(path):
    try:
        with path.open(encoding="utf-8") as stream:
            document = json.load(stream)
    except FileNotFoundError:
        return {}
    if not isinstance(document, dict) or document.get("version") != VERSION:
        raise ValueError(f"{path.name} requires version {VERSION}")
    bounds = document.get("bounds")
    if not isinstance(bounds, dict):
        raise ValueError(f"{path.name} must contain a bounds object")
    return bounds


def _write(path, bounds):
    with NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", delete=False,
    ) as stream:
        temporary = Path(stream.name)
        try:
            json.dump({"version": VERSION, "bounds": bounds}, stream, indent=2)
            stream.write("\n")
            stream.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def _locate(case, name, entry):
    if not isinstance(entry, dict) or any(
        type(entry.get(field)) is not int or entry[field] < 0 for field in _INDEX_FIELDS
    ):
        raise ValueError(f"Invalid indices for saved bounds {name!r}")
    filename = entry.get("filename")
    index = next((i for i, path in enumerate(case.files) if path is not None and path.name == filename), None)
    if index is None:
        raise ValueError(f"Spectra file {filename!r} is unavailable in this case")
    sweep, ray, first, last = (entry[field] for field in _INDEX_FIELDS)
    path = case.files[index]
    current = case.data
    dataset = nullcontext(current.ds) if current is not None and current.filename == path else Dataset(path)
    with dataset as data:
        if sweep >= len(data["sweep_start_ray_index"]):
            raise ValueError(f"Sweep index {sweep} is outside {filename}")
        start = int(data["sweep_start_ray_index"][sweep])
        end = int(data["sweep_end_ray_index"][sweep])
        if start + ray > end:
            raise ValueError(f"Ray {ray} is outside sweep index {sweep} in {filename}")
        if not first <= last < len(data["range"]):
            raise ValueError(f"Range gates {first}–{last} are outside {filename}")
        rhi = scan_mode_from_chars(data["sweep_mode"][sweep]) == "rhi"
        angle = float(data["elevation" if rhi else "azimuth"][start + ray])
        r_start, r_end = (float(data["range"][gate]) / 1000 for gate in (first, last))
    return index, "EL" if rhi else "AZ", angle, r_start, r_end


def save(state, _interactions, output, command):
    if len(command.args) != 1 or not command.args[0].strip():
        output.emit(f"Usage: :{command.name} NAME", 1)
        return
    data = state.scan_data
    if data is None or not len(state.range_window.ranges):
        output.emit("No spectra view to save", 1)
        return
    name = command.args[0]
    path = state.case.directory / FILENAME
    try:
        bounds = _read(path)
        first, last = state.range_window.gate_bounds()
        bounds[name] = {
            "filename": data.filename.name,
            "sweep_index": data.sweep,
            "n_az": data.ray,
            "n_r_start": first,
            "n_r_end": last,
        }
        _write(path, bounds)
    except (OSError, ValueError) as error:
        output.emit(str(error), 1)
        return
    output.emit(f"Saved spectra bounds {name!r}", 0)


def list_bounds(state, _interactions, output, command):
    if command.args:
        output.emit(f"Usage: :{command.name}", 1)
        return
    try:
        bounds = _read(state.case.directory / FILENAME)
    except (OSError, ValueError) as error:
        output.emit(str(error), 1)
        return

    entries = []
    for name, entry in sorted(bounds.items()):
        try:
            _, label, angle, first, last = _locate(state.case, name, entry)
            entries.append(f"  {name}\n    {label}={angle:.2f}°\n    range={first:.3f}–{last:.3f} km")
        except (OSError, ValueError, KeyError, IndexError) as error:
            entries.append(f"  {name}\n    {error}")
    output.emit("\n\n".join(entries) if entries else "No saved spectra bounds", 0)


def plot(state, _interactions, output, command):
    if len(command.args) != 1:
        output.emit(f"Usage: :{command.name} NAME", 1)
        return
    name = command.args[0]
    try:
        entry = _read(state.case.directory / FILENAME).get(name)
        if entry is None:
            raise ValueError(f"No saved spectra bounds named {name!r}")
        index, *_ = _locate(state.case, name, entry)
        manager = state.file_manager
        sweep = entry["sweep_index"]
        data = state.scan_data
        if data is not None and index == state.case.current and data.filename == state.case.current_file:
            if sweep != data.sweep:
                manager.navigate(sweep - data.sweep)
        else:
            manager.load_file(index, sweep_index=sweep)
        data = state.scan_data
        manager.step_radial(entry["n_az"] - data.ray)
        state.remember_spectra_target(data)
        state.range_window.set_gate_bounds(entry["n_r_start"], entry["n_r_end"])
    except (OSError, ValueError, KeyError, IndexError) as error:
        output.emit(str(error), 1)
        return
    output.emit(f"Restored spectra bounds {name!r}", 0)
