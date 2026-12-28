"""Read ray corrections and move occupied bins onto an unfolded velocity grid."""

import numpy as np

from frxx.core.fdSpectra import SPECTRAL_DEALIAS_FIELD


FOLD_LIMITS = np.iinfo(np.int8)


def read_folds(window, shape):
    resolved = window.product_manager.resolve_raw(SPECTRAL_DEALIAS_FIELD)
    if resolved is None:
        return np.zeros(shape, dtype=np.int8)

    values = np.ma.filled(resolved[1], 0)
    if values.shape != shape:
        raise ValueError(f"{SPECTRAL_DEALIAS_FIELD} does not match the current spectra ray")
    if values.dtype == np.int8:
        return values

    # NetCDF decoders may represent the zero fill value as NaN.
    values = np.where(np.isnan(values), 0, values)
    if np.any((values < FOLD_LIMITS.min) | (values > FOLD_LIMITS.max) | (values != np.trunc(values))):
        raise ValueError(f"{SPECTRAL_DEALIAS_FIELD} must contain signed 8-bit integer fold counts")
    return values.astype(np.int8)


def occupied_bins(values):
    """Return the bins with finite data and no mask."""
    return np.isfinite(np.ma.getdata(values)) & ~np.ma.getmaskarray(values)


def unfold_spectra(data, velocity, nyquist, folds):
    """Return the displayed data, velocity centers, and first bin on the original lattice."""
    if not np.any(folds) or nyquist <= 0:
        return data, velocity, 0
    finite = occupied_bins(data)
    if not np.any(finite & (folds != 0)):
        return data, velocity, 0

    rows, columns = np.nonzero(finite)
    n_bins = len(velocity)
    target = columns + folds[rows, columns].astype(np.intp) * n_bins
    first = min(0, int(target.min()))
    stop = max(n_bins, int(target.max()) + 1)
    unfolded = np.full((data.shape[0], stop - first), np.nan, dtype=np.result_type(data.dtype, np.float32))
    unfolded[rows, target - first] = np.ma.getdata(data)[rows, columns]
    centers = float(velocity[0]) + (2 * nyquist / n_bins) * np.arange(first, stop)
    return unfolded, centers, first
