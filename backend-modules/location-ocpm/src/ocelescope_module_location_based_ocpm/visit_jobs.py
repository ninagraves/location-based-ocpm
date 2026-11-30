"""The visits of a log, computed in the background (Nina, 2026-11-29, `overview/concepts/General/Getting Visits.md`).

As soon as a configuration is applied (and whenever the derivation or a visit setting of the settings bar changes),
the maximal visits V_max and the mapping set V_map are computed in a background thread with the settings in effect
(`global_settings.visit_settings`). The user can browse every page meanwhile; a request that needs the visits (e.g.
the visit columns of the instance page, the location graph) waits only for this computation, and usually finds it
finished. Pages that do not need visits never wait.

- `visit_inputs`: what the visit functions get from the derivation and the settings (ℓ, agg, V, W, P).
- `compute_visits`: V_max and V_map with their properties, shifts and excursions (`VisitResults`).
- `visit_key`, `schedule`, `job_for`, `current_visits`, `ready_visits`, `visit_status`: the background jobs.
- `write_store`, `read_store`: the visits as a DuckDB file, for later pages (location overview, location-based DFG).

Documented in docs/hosting/state-and-caching.md, section "Visits in the background", and docs/pages/settings-bar.md.
"""

from __future__ import annotations

import hashlib
import os
import tempfile
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import polars as pl
from pydantic import BaseModel

from ocelescope_module_location_based_ocpm.derivation import columns as c
from ocelescope_module_location_based_ocpm.derivation.pipeline import Derivation
from ocelescope_module_location_based_ocpm.global_settings import (
    VisitSettings,
    visit_settings,
)
from ocelescope_module_location_based_ocpm.state import (
    RECENT_PER_LOG,
    CachedDerivation,
    ModuleState,
    VisitJob,
)
from ocelescope_module_location_based_ocpm.visit_mapping.pipeline import (
    MappingAnalysis,
    analyse_mapping,
    derive_mapping_set,
)
from ocelescope_module_location_based_ocpm.visit_mapping.strategies import (
    StrategyLike,
    cost_optimal,
    no_vehicle_absorption,
)
from ocelescope_module_location_based_ocpm.visits import columns as v
from ocelescope_module_location_based_ocpm.visits.pipeline import (
    VisitAnalysis,
    analyse_visit_set,
)

#: Background threads for the visits; two, so that a new computation does not wait for a superseded one.
EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="visits")
#: Guards `ModuleState.visit_jobs` (requests and background threads use it).
_LOCK = threading.Lock()
#: Folder of the DuckDB files (environment variable `LOCATION_OCPM_VISIT_STORE`, else the system's temp folder).
STORE_DIR = Path(os.environ.get("LOCATION_OCPM_VISIT_STORE", Path(tempfile.gettempdir()) / "location-based-ocpm" / "visits"))


@dataclass(frozen=True)
class VisitInputs:
    """What the visit functions get from a derivation and the visit settings.

    Attributes:
        location: Column of ℓ in `Derivation.relations`: loc^k (low) or hl^k = agg(loc^k) (high).
        agg: High-level function on ℓ: the provided agg (low, provided), else None (identity; with ℓ = hl^k the
            provided agg is already applied, so the identity gives the same high-level locations).
        vehicles: V on ℓ: the vehicles (low) or their high-level locations (high).
        storage_units: W on ℓ, likewise.
        processing: The processing operations P (event ids).
        strategy: The mapping strategy (key, or the S5 object with the settings' λ).
    """

    location: str
    agg: dict[str, str] | None
    vehicles: frozenset[str]
    storage_units: frozenset[str]
    processing: tuple[str, ...]
    strategy: StrategyLike


def strategy_of(settings: VisitSettings) -> StrategyLike:
    """The strategy argument of the settings: S1 to S3 as keys, S5 with the settings' λ, S4 on its base strategy
    (Nina, 2026-11-29).

    Example: `strategy_of(VisitSettings())` is "S1"; with strategy S4 and base S5 it is S5 (λ = 0.75) where
    vehicle-only visits never absorb.
    """
    def plain(key: str) -> StrategyLike:
        return cost_optimal(settings.lam) if key == "S5" else key

    if settings.strategy == "S4":
        return no_vehicle_absorption(plain(settings.base_strategy))
    return plain(settings.strategy)


def visit_inputs(derivation: Derivation, settings: VisitSettings) -> VisitInputs:
    """The inputs of the visit functions for a derivation under visit settings.

    Example (running example, A1, A2 -> A, B1 -> B, T unmapped, V = {T}): with the defaults ℓ = loc^3, agg = the
    provided mapping, V = {T}; with Locations: high ℓ = hl^3 (A, B, T), agg = None, V = {T}; with the identity as the
    high-level function ℓ = loc^3, agg = None (visits to A1, A2, B1 and T).

    Args:
        derivation: The current derivation.
        settings: The visit settings in effect.

    Returns:
        VisitInputs: The inputs.
    """
    context = derivation.context
    high = settings.location_mode == "high"
    lift = (lambda names: frozenset(context.agg.get(n, n) for n in names)) if high else frozenset
    agg = dict(context.agg) if (not high and settings.high_level == "provided" and context.agg) else None
    processing = derivation.events.filter(pl.col(c.IS_PROCESSING).fill_null(False))[c.EVENT].to_list()
    return VisitInputs(
        location=derivation.hl if high else derivation.loc,
        agg=agg,
        vehicles=lift(context.vehicles),
        storage_units=lift(context.storage_units),
        processing=tuple(processing),
        strategy=strategy_of(settings),
    )


@dataclass
class VisitResults:
    """V_max and V_map of a derivation under visit settings.

    The analysis of V_max (`maximal`) is computed on first use, not with the visits (Nina, 2026-11-30: too slow): only
    the Visits page, the instance page's visit columns and the DuckDB file need it, the location graph does not.

    Attributes:
        settings: The visit settings.
        inputs: The inputs used (`visit_inputs`).
        mapping: `visit_mapping.pipeline.derive_mapping_set` (relations with positions, V_max, V_map).
        resolved: Properties, shifts, excursions etc. of V_map (`visit_mapping.pipeline.analyse_mapping`).
        seconds: Computing time (without the analysis of V_max).
        store: The DuckDB file (`write_store`, written after the visits are ready); None until then or if it could not
            be written.
    """

    settings: VisitSettings
    inputs: VisitInputs
    mapping: MappingAnalysis
    resolved: VisitAnalysis
    seconds: float
    store: Path | None = None
    #: The background writing of `store` (`_write_store_later`); wait on it for the file.
    store_written: Future | None = field(default=None, repr=False)
    _maximal: VisitAnalysis | None = field(default=None, repr=False)
    _maximal_lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    @property
    def location(self) -> str:
        """Column of ℓ in the relations."""
        return self.inputs.location

    @property
    def maximal(self) -> VisitAnalysis:
        """Properties, shifts, excursions etc. of V_max (`visits.pipeline.analyse_visit_set`), computed once on first use."""
        with self._maximal_lock:
            if self._maximal is None:
                self._maximal = analyse_visit_set(self.mapping.relations, self.mapping.maximal_visits, **_analysis_args(self.inputs))
            return self._maximal


def _analysis_args(inputs: VisitInputs) -> dict:
    """The keyword arguments of `analyse_visit_set` / `analyse_mapping` for the inputs (no waiting times)."""
    return dict(
        location=inputs.location,
        vehicles=inputs.vehicles,
        processing=list(inputs.processing),
        storage_units=inputs.storage_units,
        with_waiting_times=False,
    )


def compute_visits(derivation: Derivation, settings: VisitSettings) -> VisitResults:
    """V_max and V_map with everything defined for V_map (without waiting times; V_max is analysed on first use).

    Args:
        derivation: The derivation (no blocking errors).
        settings: The visit settings.

    Returns:
        VisitResults: The results (`store` not written yet).
    """
    start = time.monotonic()
    inputs = visit_inputs(derivation, settings)
    mapping = derive_mapping_set(
        derivation.relations,
        inputs.location,
        inputs.agg,
        inputs.vehicles,
        settings.kappa,
        list(inputs.processing),
        inputs.strategy,
        inputs.storage_units,
        count_timestamps=settings.count_timestamps,
        max_excursion_duration=settings.max_excursion.limit(),
    )
    resolved = analyse_mapping(mapping, **_analysis_args(inputs))
    return VisitResults(settings, inputs, mapping, resolved, time.monotonic() - start)


# region DuckDB store


def store_tables(results: VisitResults) -> dict[str, pl.DataFrame]:
    """The tables of the DuckDB file.

    - `relations`: one row per relation: hu, event, time, activity, position, location (ℓ), high_level,
      maximal_visit_id (its native maximal visit) and visit_id (its visit in V_map);
    - `maximal_visits`, `mapping_visits`: one row per visit (`VisitAnalysis.visits`);
    - `maximal_excursions`, `mapping_excursions`, `mapping_transfers`, `maximal_pairs`;
    - `settings`: one row with the visit settings as JSON.
    Durations are stored as seconds (float), since DuckDB intervals do not read back into polars.

    Args:
        results: The visits.

    Returns:
        dict[str, pl.DataFrame]: Table name -> frame.
    """
    rel = results.mapping.relations
    in_map = results.resolved.visit_relations.select(c.HU, v.POSITION, v.VISIT_ID)
    relations = (
        rel.select(
            c.HU,
            c.EVENT,
            c.TIME,
            c.ACTIVITY,
            v.POSITION,
            pl.col(results.location).alias("location"),
            v.HIGH_LEVEL,
            pl.col(v.VISIT_ID).alias("maximal_visit_id"),
        )
        .join(in_map, on=[c.HU, v.POSITION], how="left")
        .sort(c.HU, v.POSITION)
    )
    tables = {
        "relations": relations,
        "maximal_visits": results.maximal.visits,
        "mapping_visits": results.resolved.visits,
        "maximal_excursions": results.maximal.excursions,
        "mapping_excursions": results.resolved.excursions,
        "mapping_transfers": results.resolved.transfers,
        "maximal_pairs": results.maximal.pairs,
        "settings": pl.DataFrame({"settings": [results.settings.model_dump_json()]}),
    }
    return {name: durations_as_seconds(frame) for name, frame in tables.items()}


def durations_as_seconds(frame: pl.DataFrame) -> pl.DataFrame:
    """Duration columns as seconds (Float64), the other columns unchanged."""
    return frame.with_columns(
        pl.col(name).dt.total_microseconds().cast(pl.Float64) / 1e6
        for name, dtype in frame.schema.items()
        if isinstance(dtype, pl.Duration)
    )


def write_store(results: VisitResults, path: Path) -> Path:
    """Write the visits to a DuckDB file (replacing an existing one).

    Args:
        results: The visits.
        path: The file.

    Returns:
        Path: The file.
    """
    import duckdb

    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".partial")
    partial.unlink(missing_ok=True)
    with duckdb.connect(str(partial)) as con:
        for name, frame in store_tables(results).items():
            con.register("_frame", frame.to_arrow())
            con.execute(f'CREATE TABLE "{name}" AS SELECT * FROM _frame')
            con.unregister("_frame")
    partial.replace(path)
    return path


def read_store(path: Path, table: str) -> pl.DataFrame:
    """Read one table of a DuckDB file written by `write_store`.

    Example: `read_store(path, "mapping_visits")` gives V_map.

    Args:
        path: The file.
        table: A table name of `store_tables`.

    Returns:
        pl.DataFrame: The table.
    """
    import duckdb

    with duckdb.connect(str(path), read_only=True) as con:
        return pl.from_arrow(con.execute(f'SELECT * FROM "{table}"').arrow())


# endregion

# region Background jobs


def visit_key(derivation_key: str, settings: VisitSettings) -> str:
    """Cache key of the visits: the derivation's key and the visit settings."""
    return hashlib.sha256(f"{derivation_key}|{settings.model_dump_json()}".encode()).hexdigest()


#: One background thread for the DuckDB files, so that writing them never delays the next visits.
STORE_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="visit-store")


def _write_store_later(results: VisitResults, key: str) -> Future:
    """Write the DuckDB file in the background once the visits are ready (a failed write leaves `store` None)."""

    def write() -> Path | None:
        try:
            results.store = write_store(results, STORE_DIR / f"{key}.duckdb")
        except Exception:  # the file is an extra; the pages work without it
            results.store = None
        return results.store

    return STORE_EXECUTOR.submit(write)


def _run(derivation: Derivation, settings: VisitSettings, key: str) -> VisitResults:
    """The job: compute the visits; the DuckDB file follows in the background (`_write_store_later`), so the pages
    get the visits about 5 s earlier on a 1M-relation log."""
    results = compute_visits(derivation, settings)
    results.store_written = _write_store_later(results, key)
    return results


def schedule(state: ModuleState, ocel_id: str, cached: CachedDerivation | None = None) -> VisitJob | None:
    """Start computing the visits of a log's current derivation with its visit settings, unless that is already
    running or done. Returns at once.

    Called whenever a derivation becomes the current one (`configuration_routes._cache_derivation`) and after a change
    in the settings bar (`settings_routes.update_settings`).

    Args:
        state: The module state.
        ocel_id: Id of the log.
        cached: The derivation; None = the log's current one.

    Returns:
        VisitJob | None: The job; None if no configuration is applied or nothing is derived yet.
    """
    config = state.configs.get(ocel_id)
    cached = cached or state.cache.get(ocel_id)
    if config is None or cached is None or cached.derivation.errors:
        return None
    settings = visit_settings(config, state.settings.get(ocel_id))
    key = visit_key(cached.key, settings)
    with _LOCK:
        jobs = state.visit_jobs.get(ocel_id, [])
        for job in jobs:
            if job.key == key:
                state.visit_jobs[ocel_id] = [job, *(j for j in jobs if j is not job)]
                return job
        for old in jobs:
            old.future.cancel()  # only cancels a computation that has not started yet
        future: Future = EXECUTOR.submit(_run, cached.derivation, settings, key)
        job = VisitJob(key=key, derivation_key=cached.key, settings=settings, future=future, started=time.monotonic())
        state.visit_jobs[ocel_id] = [job, *(j for j in jobs if not j.future.cancelled())][:RECENT_PER_LOG]
        return job


def job_for(state: ModuleState, ocel_id: str) -> VisitJob | None:
    """The visit job of the log's current derivation and settings (started if needed)."""
    return schedule(state, ocel_id)


def current_visits(state: ModuleState, ocel_id: str) -> VisitResults:
    """The visits of the log's current derivation and settings, waiting for the background computation if needed.

    Only the calling request waits; other requests and pages are not blocked.

    Args:
        state: The module state (the derivation must be current, e.g. after the `CurrentDerivation` dependency).
        ocel_id: Id of the log.

    Returns:
        VisitResults: The visits.

    Raises:
        LookupError: If no configuration is applied or nothing is derived yet.
        Exception: The error of the computation, if it failed.
    """
    job = job_for(state, ocel_id)
    if job is None:
        raise LookupError("No configuration applied for this log yet.")
    return job.future.result()


def ready_visits(state: ModuleState, ocel_id: str) -> VisitResults | None:
    """The visits if they are already computed (no waiting; starts the computation if needed).

    Returns:
        VisitResults | None: The visits, or None while they are computed (or if the computation failed).
    """
    job = job_for(state, ocel_id)
    if job is None or not job.future.done() or job.future.cancelled() or job.future.exception() is not None:
        return None
    return job.future.result()


class VisitStatus(BaseModel):
    """State of the visits of a log, for the settings bar and the pages that show visits.

    Attributes:
        state: not_configured, running, ready or failed.
        key: Cache key of the visits (changes with the derivation and the visit settings).
        settings: The visit settings used.
        n_maximal: |V_max| (ready only).
        n_mapping: |V_map| (ready only).
        n_handling_units: Handling units with visits (ready only).
        seconds: Computing time (ready), or time since the start (running).
        error: The error (failed only).
        store: Path of the DuckDB file (ready only, if written).
    """

    state: Literal["not_configured", "running", "ready", "failed"]
    key: str | None = None
    settings: VisitSettings | None = None
    n_maximal: int | None = None
    n_mapping: int | None = None
    n_handling_units: int | None = None
    seconds: float | None = None
    error: str | None = None
    store: str | None = None


def visit_status(state: ModuleState, ocel_id: str) -> VisitStatus:
    """The state of the visits of a log (starts the computation if needed, never waits)."""
    job = job_for(state, ocel_id)
    if job is None:
        return VisitStatus(state="not_configured")
    base = dict(key=job.key, settings=job.settings)
    if not job.future.done():
        return VisitStatus(state="running", seconds=time.monotonic() - job.started, **base)
    error = job.future.exception() if not job.future.cancelled() else RuntimeError("cancelled")
    if error is not None:
        return VisitStatus(state="failed", error=str(error) or type(error).__name__, **base)
    results: VisitResults = job.future.result()
    return VisitStatus(
        state="ready",
        n_maximal=results.mapping.maximal_visits.height,
        n_mapping=results.mapping.mapping.height,
        n_handling_units=results.mapping.mapping[c.HU].n_unique(),
        seconds=results.seconds,
        store=str(results.store) if results.store else None,
        **base,
    )


# endregion
