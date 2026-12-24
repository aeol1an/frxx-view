"""Interactive sweep and bad-pulse markers for IQ QC."""

from dataclasses import dataclass
from itertools import count
from math import isfinite
from pathlib import Path

import numpy as np
from matplotlib.backend_bases import MouseButton

from frxxv.plotting.pointing import PulseAngles
from frxxv.shell.qc_export import Sweep, write_sweeps


_COLORS = {"start": "tab:green", "volume": "tab:blue", "end": "tab:orange", "bad": "tab:red"}
_START_KINDS = {"start", "volume"}
# A start and end both include their pulse.
_MARKER_ORDER = {"start": 0, "volume": 0, "bad": 1, "end": 2}
_PICK_PROMPTS = {
    "newsweep": "Double-click the first pulse of each new sweep.",
    "endsweep": "Double-click the last pulse of each sweep.",
    "newvol": "Double-click a sweep start to toggle a volume boundary.",
    "del": "Double-click near each marker to remove it.",
}


@dataclass(frozen=True)
class Marker:
    pulse: int
    kind: str
    bad_range: int | None = None


class SweepEditor:
    def __init__(self, blocks: list[PulseAngles], plot_controller, output, dest: Path, close):
        self.blocks = blocks
        self.plot_controller = plot_controller
        self.output = output
        self.dest = dest
        self.close = close
        self.markers: list[Marker] = []
        self._overlay_ids: dict[str, str] = {}
        self._bad_range_ids = count()
        self._action: str | None = None
        self._anchor_file_boundaries = False
        self._first_bad_pulse: int | None = None

    @property
    def commands(self):
        return dict.fromkeys((*_PICK_PROMPTS, "bad", "fb", "fbanchor", "taz", "write"), self.execute)

    def execute(self, state, interactions, output, command):
        action = command.name
        if action == "taz":
            try:
                value, = command.args
                azimuth = float(value)
            except ValueError:
                azimuth = float("nan")
            if not isfinite(azimuth):
                output.emit("Usage: :taz AZIMUTH (one finite number in degrees)", 1)
                return
        elif command.args:
            output.emit(f":{action} does not accept arguments", 1)
            return

        if action == "fbanchor":
            self._anchor_file_boundaries = not self._anchor_file_boundaries
            message = "on" if self._anchor_file_boundaries else "off"
            output.emit(f"File boundary anchoring {message}.", 0)
            return

        if action in _PICK_PROMPTS or action == "bad":
            previous = self._action
            self._cancel_pick()
            if action == "bad":
                self._action = action
                output.emit("Double-click both ends of one bad-pulse range within the same sweep.", 0)
            elif previous == action:
                output.emit(f":{action} mode off.", 0)
            else:
                self._action = action
                output.emit(f":{action} mode on. {_PICK_PROMPTS[action]} Repeat :{action} to exit.", 0)
            return

        try:
            if action == "write":
                sweeps = self._sweeps_for_export()
                count = write_sweeps(self.blocks, sweeps, self.dest)
                output.emit(f"Wrote {count} IQ sweep file(s) to {self.dest}.", 0)
                self.close()
            elif action == "fb":
                file_marks = (
                    marker
                    for block in self.blocks
                    for marker in (Marker(block.first, "start"), Marker(block.last, "end"))
                )
                added = self._add_boundaries(file_marks)
                output.emit(f"Added {added} file boundary marker(s).", 0)
            else:
                starts = (Marker(pulse, "start") for pulse in _crossings(self.blocks, azimuth))
                added = self._add_boundaries(starts)
                output.emit(f"Added {added} sweep start marker(s).", 0)
        except (ValueError, OSError, RuntimeError, TypeError, IndexError, AttributeError, KeyError) as error:
            output.emit(str(error), 1)

    def click(self, event):
        if (self._action is None or not event.dblclick or event.button != MouseButton.LEFT
                or event.inaxes is None or event.xdata is None):
            return
        pulse = max(0, min(round(event.xdata), self.blocks[-1].last))
        try:
            if self._action == "bad":
                self._pick_bad(pulse)
            elif self._action == "newvol":
                self._toggle_volume(event.xdata)
            elif self._action == "del":
                if not self.markers:
                    self.output.emit("There are no markers to remove.", 1)
                    return
                index = min(range(len(self.markers)),
                            key=lambda i: (abs(self.markers[i].pulse - event.xdata), -i))
                self._validate_markers(self.markers[:index] + self.markers[index + 1:])
                marker = self.markers.pop(index)
                self._draw(marker.kind)
                self.output.emit(f"Removed {marker.kind} marker at pulse {marker.pulse:,}.", 0)
            else:
                kind = "start" if self._action == "newsweep" else "end"
                if self._anchor_file_boundaries:
                    boundaries = (block.first if kind == "start" else block.last for block in self.blocks)
                    pulse = min(boundaries, key=lambda boundary: abs(boundary - event.xdata))
                if self._add_boundaries((Marker(pulse, kind),)):
                    self.output.emit(f"Marked sweep {kind} at pulse {pulse:,}.", 0)
                else:
                    self.output.emit(f"A sweep {kind} already exists at pulse {pulse:,}.", 0)
        except ValueError as error:
            self.output.emit(str(error), 1)

    def _cancel_pick(self):
        self._action = None
        if self._first_bad_pulse is not None:
            self._first_bad_pulse = None
            self._draw("bad")

    def _toggle_volume(self, pulse):
        candidates = (i for i, marker in enumerate(self.markers) if marker.kind in _START_KINDS)
        index = min(candidates, key=lambda i: abs(self.markers[i].pulse - pulse), default=None)
        if index is None:
            raise ValueError("Place a sweep start before marking a new volume.")
        original = self.markers[index]
        kind = "volume" if original.kind == "start" else "start"
        self.markers[index] = Marker(original.pulse, kind)
        self._draw(original.kind)
        self._draw(kind)
        message = "Marked new volume" if kind == "volume" else "Restored sweep start"
        self.output.emit(f"{message} at pulse {original.pulse:,}.", 0)

    def _pick_bad(self, pulse: int):
        sweep_start = self._active_sweep(pulse)
        if sweep_start is None:
            raise ValueError("Bad-pulse markers must be inside an active sweep.")
        first = self._first_bad_pulse
        if first is None:
            self._first_bad_pulse = pulse
            self._draw("bad")
            self.output.emit("Double-click the other end within the same sweep.", 0)
            return
        if self._active_sweep(first) != sweep_start:
            raise ValueError("Both bad-pulse markers must be inside the same sweep.")
        first, last = sorted((first, pulse))
        group = next(self._bad_range_ids)
        self.markers.extend((Marker(first, "bad", group), Marker(last, "bad", group)))
        self._cancel_pick()
        self.output.emit(f"Marked bad pulses {first:,} through {last:,}.", 0)

    def _active_sweep(self, pulse: int) -> int | None:
        active = None
        for marker in self._ordered_boundaries(self.markers):
            if marker.pulse > pulse:
                break
            if marker.kind in _START_KINDS:
                active = marker.pulse
            elif marker.pulse < pulse:
                active = None
        return active

    @staticmethod
    def _marker_key(marker):
        return marker.pulse, _MARKER_ORDER[marker.kind]

    @classmethod
    def _ordered_boundaries(cls, markers):
        return sorted((m for m in markers if m.kind != "bad"),
                      key=cls._marker_key)

    @classmethod
    def _validate_markers(cls, markers):
        active = None
        bad_starts = {}
        for marker in sorted(markers, key=cls._marker_key):
            if marker.kind in _START_KINDS:
                active = marker.pulse
            elif marker.kind == "end":
                if active is None:
                    raise ValueError(f"Sweep end at pulse {marker.pulse:,} needs a preceding sweep start.")
                active = None
            elif marker.bad_range in bad_starts:
                first, sweep = bad_starts.pop(marker.bad_range)
                if active is None or active != sweep:
                    raise ValueError(
                        f"Bad-pulse range {first:,} through {marker.pulse:,} must stay within one sweep."
                    )
            else:
                bad_starts[marker.bad_range] = (marker.pulse, active)

    def _add_boundaries(self, markers) -> int:
        existing = set(self.markers)
        existing.update(Marker(marker.pulse, "start") for marker in self.markers if marker.kind == "volume")
        new = self._ordered_boundaries(set(markers) - existing)
        if not new:
            return 0
        self._validate_markers((*self.markers, *new))
        self.markers.extend(new)
        for kind in {marker.kind for marker in new}:
            self._draw(kind)
        return len(new)

    def _sweeps_for_export(self) -> list[Sweep]:
        boundaries = self._ordered_boundaries(self.markers)
        if not boundaries or boundaries[-1].kind != "end":
            raise ValueError("Mark the end of the final sweep with :endsweep before writing.")
        if self._first_bad_pulse is not None:
            raise ValueError("Finish or cancel the open bad-pulse selection before writing.")
        self._validate_markers(self.markers)

        sweeps = []
        volume, number = 0, -1
        first = None
        bad = {}

        def finish(last):
            if any(len(pair) != 2 for pair in bad.values()):
                raise ValueError("Each bad-pulse range needs two red markers before writing.")
            sweeps.append(Sweep(first, last, volume, number, tuple(tuple(pair) for pair in bad.values())))

        for marker in sorted(self.markers, key=self._marker_key):
            if marker.kind in _START_KINDS:
                if first is not None:
                    finish(marker.pulse - 1)
                if marker.kind == "volume" and number >= 0:
                    volume, number = volume + 1, 0
                else:
                    number += 1
                first = marker.pulse
                bad = {}
            elif marker.kind == "end":
                finish(marker.pulse)
                first = None
            elif first is None:
                raise ValueError("Each bad-pulse range must be inside a sweep before writing.")
            else:
                bad.setdefault(marker.bad_range, []).append(marker.pulse)
        return sweeps

    def _draw(self, kind: str):
        pulses = [marker.pulse for marker in self.markers if marker.kind == kind]
        if kind == "bad" and self._first_bad_pulse is not None:
            pulses.append(self._first_bad_pulse)
        if kind in self._overlay_ids:
            self.plot_controller.update(self._overlay_ids[kind], x=pulses)
        elif pulses:
            self._overlay_ids[kind] = self.plot_controller.vertical_lines(
                pulses, colors=_COLORS[kind], linewidth=1.3,
            )


def _crossings(blocks: list[PulseAngles], azimuth: float):
    """Yield the later pulse of each crossing along the shorter angular arc."""
    previous = np.nan
    target = azimuth % 360
    for block in blocks:
        with np.errstate(invalid="ignore"):
            offsets = (block.azimuth.astype(np.float64) - target + 180) % 360 - 180
        before = np.concatenate(([previous], offsets[:-1]))
        crossed = ((before < 0) & (offsets >= 0)) | ((before > 0) & (offsets <= 0))
        indices = np.flatnonzero(crossed & (np.abs(offsets - before) < 180))
        yield from (block.first + int(index) for index in indices)
        previous = offsets[-1]
