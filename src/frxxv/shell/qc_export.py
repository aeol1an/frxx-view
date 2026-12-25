"""Assemble and save IQ sweeps selected in the QC window."""

from bisect import bisect_right
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from frxx.core import IQ
from frxx.io import DelayedCompute, frxxDataFromFile
from frxx.utils.pathUtils import pathToJson

from frxxv.plotting.pointing import PulseAngles


@dataclass(frozen=True)
class Sweep:
    first: int
    last: int
    volume: int
    number: int
    bad_ranges: tuple[tuple[int, int], ...]


def write_sweeps(blocks: list[PulseAngles], sweeps: list[Sweep], dest: Path) -> int:
    """Save one header-only file per sweep, with relative IQ recipes."""
    dest.mkdir(parents=True, exist_ok=True)
    starts = [block.first for block in blocks]
    with ExitStack() as staging:
        staged = {}
        for sweep in sweeps:
            with ExitStack() as inputs:
                iq, fragments = _assemble(_source_fragments(blocks, starts, sweep), sweep, inputs)
                target = dest / iq.constructFilename()
                if target in staged or target.exists():
                    raise FileExistsError(f"Output already exists: {target}")
                _set_recipe(iq, target, fragments)
                with NamedTemporaryFile(dir=dest, prefix=".qciq-", suffix=".nc", delete=False) as file:
                    temporary = Path(file.name)
                staging.callback(temporary.unlink, missing_ok=True)
                iq.save(temporary, omit=iq.dataVars)
                staged[target] = temporary

        # Reserve names exclusively and roll back this batch if publication fails.
        with ExitStack() as rollback:
            for target, temporary in staged.items():
                with target.open("xb"):
                    pass
                rollback.callback(target.unlink, missing_ok=True)
                temporary.replace(target)
            rollback.pop_all()
    return len(staged)


def _kept_ranges(sweep: Sweep):
    first = sweep.first
    for bad_first, bad_last in sorted(sweep.bad_ranges):
        if first < bad_first:
            yield first, bad_first - 1
        first = max(first, bad_last + 1)
    if first <= sweep.last:
        yield first, sweep.last


def _source_fragments(blocks: list[PulseAngles], starts: list[int], sweep: Sweep):
    for first, last in _kept_ranges(sweep):
        for block in blocks[bisect_right(starts, first) - 1:bisect_right(starts, last)]:
            yield block, max(first, block.first) - block.first, min(last, block.last) - block.first


def _assemble(source_fragments, sweep: Sweep, inputs: ExitStack):
    iq = None
    fragments = []
    for block, first, last in source_fragments:
        part = frxxDataFromFile(block.path)
        inputs.callback(part.ds.close)
        if not isinstance(part, IQ) or not part.dataVars:
            raise ValueError(f"{block.path} has no IQ fields to export.")
        if part.ds.sizes["time"] != block.last - block.first + 1:
            raise ValueError(f"Pulse count changed in {block.path}. Reopen IQ QC before exporting.")
        if last + 1 < part.ds.sizes["time"]:
            part, _ = part.breakAt(last + 1)
        if first:
            _, part = part.breakAt(first)

        # The new recipe covers the assembled sweep, not the unsplit input.
        part.ds = part.ds.drop_vars("frxx_delayed_compute", errors="ignore").isel(sweep=slice(0, 1))
        part.ds.attrs.pop("frxx_delayed_compute", None)
        part.setSweep()
        part.setVolume(sweep.volume)
        if iq is None:
            iq = part
        else:
            if any(not iq.ds[dim].equals(part.ds[dim]) for dim in ("range", "pol", "iqdim")):
                raise ValueError(f"Cannot concatenate {block.path} with different IQ coordinates.")
            iq = iq.concat(part)
        fragments.append((block.path, first, last))

    if iq is None:
        raise ValueError(f"All pulses in the sweep starting at {sweep.first:,} are marked bad.")
    time = iq.ds["time"].values + datetime.fromisoformat(iq.ds.attrs["start_datetime"]).timestamp()
    iq.setTime(time, time[0], time[-1])
    iq.setSweep(sweep.number)
    iq.ds["sweep_mode"].load()
    return iq, fragments


def _set_recipe(iq: IQ, target: Path, fragments):
    recipe = DelayedCompute(filePath=target)
    paths = [(pathToJson(path), first, last) for path, first, last in fragments]
    for field in iq.dataVars:
        recipe.addComputation(
            "frxx.core.fdIQ.readIQFragments", [field],
            {"fragments": [
                {"input": recipe.dependency(path, "IQ", field), "pulses": [first, last]}
                for path, first, last in paths
            ], "dtype": iq.ds[field].dtype.str},
            scope="file",
        )
    iq.setDelayedCompute(recipe)
