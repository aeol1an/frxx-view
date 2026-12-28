"""Edit and display signed fold counts on the original spectra grid."""

import numpy as np

from frxx.core.fdSpectra import SPECTRAL_DEALIAS_ATTRS, SPECTRAL_DEALIAS_ENCODING, SPECTRAL_DEALIAS_FIELD
from frxxv.plotting.spectral_dealias import FOLD_LIMITS, read_folds


_COLORS = ("violet", "indigo", "blue", "green", "yellow", "orange", "red")
_SESSION = "spectra_dealias"


class DealiasContours:
    scope = "window"

    def __init__(self, window):
        self.window = window
        self.overlays = []
        window.state.scan_changed.connect(self.refresh)

    def close(self, reason):
        self.window.state.scan_changed.disconnect(self.refresh)
        self._clear()

    def _clear(self):
        for identifier in self.overlays:
            self.window.plot_controller.remove(identifier)
        self.overlays.clear()

    def refresh(self):
        self._clear()
        data = self.window.state.scan_data
        if data is None:
            return
        velocity, ranges = data.doppler, data.rkm
        if len(velocity) < 2 or len(ranges) < 2:
            return
        try:
            folds = read_folds(self.window, (len(ranges), len(velocity)))
        except ValueError as error:
            self.window.shell_output.emit(str(error), 1)
            return

        low, high = int(folds.min()), int(folds.max())
        for index in range(max(-low, high)):
            magnitude = index + 0.5
            color = _COLORS[min(index, len(_COLORS) - 1)]
            for level in (-magnitude, magnitude):
                if low < level < high:
                    identifier = self.window.plot_controller.contour(
                        velocity, ranges, folds,
                        levels=[level], colors=[color],
                        linewidths=max(0.1, round(1.2 - 0.1 * index, 1)),
                        linestyles="dashed" if level < 0 else "solid",
                        zorder=10 + 10 * index / -FOLD_LIMITS.min,
                    )
                    self.overlays.append(identifier)


def show_dealias(app_state, interactions, output, command):
    if command.args:
        output.emit(f":{command.name} does not accept arguments", 1)
        return
    interactions.stop("boundary")
    app_state.show_spectra_dealias = not interactions.stop(_SESSION)
    interactions.window.panel_grid._update_all_panels()
    if not app_state.show_spectra_dealias:
        output.emit("Spectral dealias contours off", 0)
        return
    contours = DealiasContours(interactions.window)
    interactions.start(_SESSION, contours)
    contours.refresh()
    output.emit("Spectral dealias contours on", 0)


def unfold(app_state, interactions, output, command):
    try:
        argument, = command.args
        fold = int(argument)
        if not FOLD_LIMITS.min <= fold <= FOLD_LIMITS.max:
            raise ValueError
    except ValueError:
        output.emit(f"Usage: :{command.name} FOLD (an integer from -128 to 127)", 1)
        return

    data = app_state.scan_data
    if data is None:
        output.emit("No spectra ray is currently loaded", 1)
        return
    selected = interactions.masks.boundary_selection
    if selected is None or not np.any(selected):
        output.emit(f":{command.name} requires a closed boundary around one or more bins", 1)
        return

    shape = len(data.rkm), len(data.doppler)
    if selected.shape != shape:
        output.emit("Boundary selection does not match the current spectra ray", 1)
        return
    window = interactions.window
    try:
        folds = read_folds(window, shape)
        if np.all(folds[selected] == fold):
            output.emit(f"Selected bins already have fold {fold}", 0)
            return
        replacement = folds.copy()
        replacement[selected] = fold
        edits = window.edit_manager
        if edits.product_definition(SPECTRAL_DEALIAS_FIELD) is None:
            edits.record_new_product(SPECTRAL_DEALIAS_FIELD, {
                "data": replacement,
                "attrs": SPECTRAL_DEALIAS_ATTRS,
                "encoding": SPECTRAL_DEALIAS_ENCODING,
                "dims": ("range", "velocity"),
            })
        else:
            edits.record_edit(SPECTRAL_DEALIAS_FIELD, replacement)
    except (ValueError, OSError) as error:
        output.emit(str(error), 1)
        return

    contours = interactions.get(_SESSION)
    if contours is not None:
        contours.refresh()
    else:
        window.panel_grid._update_all_panels()
    output.emit(f"Set {np.count_nonzero(selected)} spectra bins to fold {fold}", 0)
