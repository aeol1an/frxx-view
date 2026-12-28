"""Native frxx NetCDF moments and spectra."""

import json
from pathlib import Path

import dask
import numpy as np
from netCDF4 import Dataset

from frxx.core import moments, spectra
from frxx import masks
from frxx.io import frxxDataFromFile
from frxxv.controllers.edit_manager import MASK_PRODUCT
from frxxv.controllers.product_manager import ProductDefinition
from ..file_ingestible import FileIngestible


def scan_mode_from_chars(chars) -> str:
    mode = "".join(np.asarray(chars).astype("U").ravel()).strip(" \x00").casefold()
    return "rhi" if mode in {"rhi", "manual_rhi", "elevation_surveillance"} else "ppi"


class FrxxFile(FileIngestible):
    overwritable = True

    def __init__(self, filename):
        self.filename = Path(filename)
        self.data = frxxDataFromFile(filename)
        if not isinstance(self.data, (moments, spectra)):
            self.close()
            raise ValueError(f"{filename} does not contain frxx moments or spectra")
        self.ds = self.data.ds
        self.kind = self.data.type
        self.products = list(self.data.dataVars)
        if self.kind == "spectra" and "SNRH" not in self.products and "PSDH" in self.products:
            self.products.append("SNRH")
        self.nsweeps = self.ds.sizes["sweep"]
        self.firstSweep()

    def close(self):
        self.data.ds.close()

    @property
    def ray_slice(self):
        return self._sweep_slice(self.sweep)

    def _sweep_slice(self, index):
        first = int(self.ds["sweep_start_ray_index"].isel(sweep=index).values)
        last = int(self.ds["sweep_end_ray_index"].isel(sweep=index).values)
        return slice(first, last + 1)

    @property
    def sweep_number(self):
        return int(self.ds["sweep_number"].isel(sweep=self.sweep).values)

    @property
    def scan_mode(self):
        return scan_mode_from_chars(self.ds["sweep_mode"].isel(sweep=self.sweep).values)

    @property
    def ray_index(self):
        return self.ray_slice.start + self.ray

    @property
    def ray_count(self):
        bounds = self.ray_slice
        return bounds.stop - bounds.start

    @property
    def doppler(self):
        first, last = self.data.sb[self.ray_index]
        bins = int(last - first + 1)
        return np.fft.fftshift(np.fft.fftfreq(bins)) * (2 * abs(self.va[self.ray]))

    def get_field(self, name):
        if self.kind == "moments":
            return self.ds[name].isel(time=self.ray_slice).values
        if name == "SNRH" and name not in self.ds:
            return self.get_field("PSDH") - self.data.N0H
        self.data.loadRay(self.ray_index)
        return np.asarray(self.data.getDataField(name)[self.ray_index])

    def get_product(self, name):
        if name == "SNRH" and name not in self.ds:
            return ProductDefinition(data=self.get_field(name), attrs={"units": "dB"})
        field = self.ds[name]
        return ProductDefinition(self.get_field(name), dict(field.attrs), dict(field.encoding), field.dims)

    def fieldAvail(self, name):
        return name in self.products

    @property
    def editable_mask(self):
        return self.kind == "moments"

    @property
    def mask_flags(self):
        if "mask" not in self.ds:
            return None
        if self.kind == "spectra":
            self.data.loadRay(self.ray_index)
            return np.asarray(self.data.mask[self.ray_index])
        return self.ds["mask"].isel(time=self.ray_slice).values

    def constructTimeStr(self, ray_index=None):
        return self.data.constructTimeStr(self.ray_slice.start + (self.ray if ray_index is None else ray_index))

    @property
    def instrumentName(self):
        return self.ds.attrs["instrument_name"]

    @property
    def latitude(self):
        return float(self.ds["latitude"].values)

    @property
    def longitude(self):
        return float(self.ds["longitude"].values)

    @property
    def altitude(self):
        return float(self.ds["altitude"].values)

    @property
    def rkm(self):
        return self.data.rkm

    def _ray_values(self, name):
        return self.ds[name].isel(time=self.ray_slice).values

    az = property(lambda self: self._ray_values("azimuth"))
    el = property(lambda self: self._ray_values("elevation"))
    va = property(lambda self: self._ray_values("nyquist_velocity"))
    pw = property(lambda self: self._ray_values("pulse_width"))
    prt = property(lambda self: self._ray_values("prt"))
    wavelength = property(lambda self: self._ray_values("wavelength"))
    ra = property(lambda self: 299_792_458.0 * self.prt / 2)

    @property
    def fixedAngle(self):
        return float(self.ds["fixed_angle"].isel(sweep=self.sweep).values)

    def select_sweep(self, index):
        self.sweep = index
        self.ray = 0

    def nextSweep(self):
        if self.sweep + 1 == self.nsweeps:
            return False
        self.select_sweep(self.sweep + 1)
        return True

    def prevSweep(self):
        if self.sweep == 0:
            return False
        self.select_sweep(self.sweep - 1)
        return True

    def firstSweep(self):
        self.select_sweep(0)

    def lastSweep(self):
        self.select_sweep(self.nsweeps - 1)

    def write_full_file(self, filename, edit_history=None, *, mask_flags=None):
        output = type(self.data)(self.ds)
        with Dataset(self.filename) as original:
            omitted = set(output.dataVars).difference(original.variables)
        if self.kind == "moments":
            omitted.difference_update(self._apply_edits(output, edit_history))
            self._apply_mask_edits(output, edit_history, mask_flags)
        with dask.config.set(scheduler="synchronous"):
            output.save(filename, omit=sorted(omitted))

    def _apply_mask_edits(self, output, history, current_flags):
        edited_sweeps = {
            index: edits[MASK_PRODUCT].current
            for index, edits in enumerate(history or ())
            if MASK_PRODUCT in edits and edits[MASK_PRODUCT].has_current
        }
        if not edited_sweeps and current_flags is None:
            return
        flags = np.array(output.mask, dtype=np.uint64, copy=True)
        for index, lower in edited_sweeps.items():
            sweep = flags[self._sweep_slice(index)]
            if lower is None or lower.dtype != np.uint32 or lower.shape != sweep.shape:
                raise ValueError(f"Invalid mask edit for sweep {index}")
            sweep &= np.uint64(masks.FRXXV_BITS | masks.USER_BITS)
            sweep |= lower
        if current_flags is not None:
            if current_flags.shape != flags[self.ray_slice].shape:
                raise ValueError("Mask flags do not match the current moment sweep")
            flags[self.ray_slice] = current_flags
        output.setMask(flags, output.ds[MASK_PRODUCT].attrs.get("comment", ""))

    def _apply_edits(self, output, history):
        changed = set()
        products = {key for edits in (history or ()) for key in edits}
        for name in products - {MASK_PRODUCT}:
            entries = [(i, edits[name]) for i, edits in enumerate(history)
                       if name in edits and edits[name].has_current]
            if not entries:
                continue
            changed.add(name)
            if len(entries) == self.nsweeps and all(edit.current is None for _, edit in entries):
                output.ds = output.ds.drop_vars(name, errors="ignore")
                output.dataVars = [field for field in output.dataVars if field != name]
                continue
            definitions = (edit.definition() for _, edit in reversed(entries))
            definition = next((item for item in definitions if item is not None), None)
            if name in output.ds:
                field = output.ds[name]
                values = np.array(field.values, dtype=np.result_type(field.dtype, np.float32), copy=True)
                attrs, encoding = dict(field.attrs), dict(field.encoding)
            elif definition is not None:
                values = np.full((self.ds.sizes["time"], self.ds.sizes["range"]), np.nan, dtype=np.float32)
                attrs, encoding = {}, {}
            else:
                raise ValueError(f"Cannot modify missing product {name!r} without a variable definition")
            if definition is not None:
                attrs = definition.get("attrs", {})
                encoding = definition.get("encoding", {})
            for index, edit in entries:
                current = edit.current
                values[self._sweep_slice(index)] = np.nan if current is None else np.ma.asarray(
                    current["data"] if isinstance(current, dict) else current, dtype=float,
                ).filled(np.nan)
            output.ds[name] = output._constructDataArray(values, ["time", "range"], attrs, encoding)
            if name not in output.dataVars:
                output.dataVars.append(name)
        output.ds.attrs["data_vars"] = json.dumps(output.dataVars)
        return changed

    def write_sweeps(self, directory, edit_history=None, *, mask_flags=None):
        if self.nsweeps != 1:
            raise ValueError("Use :write to save a native frxx file with multiple sweeps")
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / self.filename.name
        if target.exists():
            raise FileExistsError(target)
        self.write_full_file(target, edit_history, mask_flags=mask_flags)
        return (target,)
