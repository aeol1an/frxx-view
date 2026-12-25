"""Window-scoped resolution of configured, edited, and source products."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, dataclass, field
from typing import TYPE_CHECKING, Any

import numpy as np

from frxxv.controllers.edit_manager import MASK_PRODUCT
from frxxv.config import USER_CONFIG
from frxxv.state import ProductSpec

if TYPE_CHECKING:
    from matplotlib.colors import Colormap


_MISSING = object()


@dataclass(frozen=True)
class ResolvedProduct:
    raw_field: str
    data: Any
    title: str
    cmap: str | Colormap
    vmin: float
    vmax: float
    nticks: int
    units: str


@dataclass
class ProductDefinition:
    """Ingest-provided definition of a complete data variable."""

    data: Any
    attrs: dict[str, Any] = field(default_factory=dict)
    encoding: dict[str, Any] = field(default_factory=dict)
    dims: tuple[str, ...] = ()


class ProductManager:
    """Choose effective product data for one data window."""

    def __init__(self, window):
        self.window = window

    def select_initial(self, panel_index: int) -> ProductSpec | None:
        """Resolve the configured startup product for one panel."""
        initial = USER_CONFIG.user_config[
            "spectra_initial_products" if self.window.state.type == "spectra" else "initial_products"
        ]
        if panel_index < 0 or panel_index >= len(initial):
            return None
        return self.select_registered(initial[panel_index])

    def select_registered(self, requested: str) -> ProductSpec | None:
        """Build a registered specification, using a missing-data fallback."""
        configured = self._registered_config(requested)
        if configured is None:
            return None
        title, config = configured
        priorities = config["priority"]
        raw_field = self._first_priority_name(priorities)
        if raw_field is None:
            if not priorities:
                return None
            raw_field = priorities[0]
        vmin, vmax, nticks = config["clims"]
        return ProductSpec(
            raw_field=raw_field,
            title=title,
            cmap=config["cmap"],
            vmin=float(vmin),
            vmax=float(vmax),
            nticks=int(nticks),
            units=config["units"],
            registered_name=title,
        )

    def resolve(self, product: ProductSpec | None) -> ResolvedProduct | None:
        """Resolve a specification against edits first, then source data."""
        if product is None:
            return None

        if product.registered_name is None:
            data = self._candidate_data(product.raw_field)
            if data is _MISSING:
                data = self._empty_sweep()
                if data is None:
                    return None
            raw_field = product.raw_field
        else:
            configured = self._registered_config(product.registered_name)
            if configured is None:
                return None
            _title, config = configured
            raw_field = self._first_priority_name(config["priority"])
            if raw_field is None:
                raw_field = product.raw_field
            data = self._candidate_data(raw_field)
            if data is _MISSING:
                data = self._empty_sweep()
                if data is None:
                    return None

        return ResolvedProduct(
            raw_field=raw_field,
            data=data,
            title=product.title,
            cmap=product.cmap,
            vmin=product.vmin,
            vmax=product.vmax,
            nticks=product.nticks,
            units=product.units,
        )

    def no_product(self) -> ResolvedProduct | None:
        """Provide a blank field for a panel with no selected product."""
        data = self._empty_sweep()
        if data is None:
            return None
        return ResolvedProduct(
            raw_field="",
            data=data,
            title="No Product",
            cmap="gray",
            vmin=0.0,
            vmax=1.0,
            nticks=2,
            units="",
        )

    def available_products(self) -> list[str]:
        """List every raw product addressable by product navigation."""
        return self._known_product_names()

    def resolve_raw(self, requested: str) -> tuple[str, Any] | None:
        """Resolve one known raw product name case-insensitively."""
        requested_key = requested.casefold()
        raw_field = next(
            (
                name
                for name in self._known_product_names()
                if name.casefold() == requested_key
            ),
            None,
        )
        if raw_field is None:
            return None
        data = self._candidate_data(raw_field)
        if data is _MISSING:
            data = self._empty_sweep()
            if data is None:
                return None
        return raw_field, data

    def full_product(self, requested: str) -> tuple[str, dict[str, Any]] | None:
        """Resolve a raw product and return a complete editable definition."""
        resolved = self.resolve_raw(requested)
        if resolved is None:
            return None
        raw_field, effective_data = resolved

        found, edit = self.window.edit_manager.current_entry(raw_field)
        if found and isinstance(edit, dict):
            product = deepcopy(edit)
        else:
            product = self.window.edit_manager.product_definition(raw_field)
            ingestible = self.window.state.scan_data
            if product is None:
                if (
                    ingestible is not None
                    and raw_field in (ingestible.products or ())
                ):
                    product = asdict(ingestible.get_product(raw_field))
                else:
                    product = {}
        product["data"] = deepcopy(effective_data)
        return raw_field, product

    def _first_priority_name(self, priorities) -> str | None:
        """Return the first known product in configured priority order."""
        known = {
            name.casefold(): name
            for name in self._known_product_names()
        }
        return next(
            (
                known[raw_field.casefold()]
                for raw_field in priorities
                if raw_field.casefold() in known
            ),
            None,
        )

    def _known_product_names(self) -> list[str]:
        """List source and edit-history names, regardless of edit cursor."""
        ingestible = self.window.state.scan_data
        if ingestible is None:
            return []
        names = set(ingestible.products or ())
        names.update(self.window.edit_manager.product_names())
        if getattr(ingestible, "editable_mask", False):
            names.discard(MASK_PRODUCT)
        return sorted(names)

    def _candidate_data(self, raw_field: str):
        found, edit = self.window.edit_manager.current_entry(raw_field)
        if found:
            if edit is None:
                return _MISSING
            if isinstance(edit, dict):
                if "data" not in edit:
                    raise ValueError(
                        f"Edited product {raw_field!r} has no 'data' member"
                    )
                return edit["data"]
            return edit

        ingestible = self.window.state.scan_data
        if ingestible is None or raw_field not in (ingestible.products or ()):
            return _MISSING
        return ingestible[raw_field]

    def _empty_sweep(self):
        """Return an all-NaN field matching the current sweep geometry."""
        ingestible = self.window.state.scan_data
        if ingestible is None:
            return None
        if self.window.state.type == "spectra":
            return np.full((len(ingestible.rkm), len(ingestible.doppler)), np.nan)
        return np.full(
            (len(ingestible.az), len(ingestible.rkm)),
            np.nan,
            dtype=float,
        )

    def _registered_config(self, requested: str):
        requested_key = requested.casefold()
        group = "spectra_products" if self.window.state.type == "spectra" else "products"
        for title, config in USER_CONFIG.user_config[group].items():
            aliases = config["priority"]
            if requested_key == title.casefold() or any(
                requested_key == alias.casefold() for alias in aliases
            ):
                return title, config
        return None
