"""Mapping sets in one call: maximal visits, then one strategy per trace, then the visits table
(`derive_mapping_set`); and properties, shifts, dwell and waiting times on a mapping set (`analyse_mapping`).

The evaluation metrics of a mapping set and the comparison of strategies by them are archived
(`archive/visit_mapping/`, see `archive/README.md`)."""

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import timedelta

import polars as pl

from ..visits.maximal import derive_maximal_visits
from ..visits.pipeline import VisitAnalysis, analyse_visit_set
from .segments import mapping_visits, segments_frame
from .strategies import StrategyLike, segment_trace, strategy_name
from .traces import add_mapping_inputs, split_traces, storage_high_levels


@dataclass
class MappingAnalysis:
    """The results of `derive_mapping_set` (eager frames).

    Attributes:
        relations: The relations of the maximal visits (`derive_maximal_visits`) with on_vehicle and
            is_processing_event.
        maximal_visits: V_max.
        mapping: V_map: one row per visit with the columns of the maximal visits plus maximal_visit_id.
        strategy: Name of the strategy.
    """

    relations: pl.DataFrame
    maximal_visits: pl.DataFrame
    mapping: pl.DataFrame
    strategy: str


def map_traces(
    relations: pl.DataFrame,
    maximal_visits: pl.DataFrame,
    strategy: StrategyLike = "S1",
    location: str = "loc",
    handling_units: Collection[str] | None = None,
    storage_high_levels: Collection[str] = (),
) -> pl.DataFrame:
    """Apply a strategy to every trace and return the segments.

    Args:
        relations: Output of `traces.add_mapping_inputs` on the relations of `derive_maximal_visits`.
        maximal_visits: The maximal visits.
        strategy: A key of `strategies.STRATEGIES`, a local rule, or a strategy object.
        location: Column of loc.
        handling_units: Only these handling units; None = all.
        storage_high_levels: High-level locations containing a storage unit (for the storage tie-break).

    Returns:
        pl.DataFrame: `segments.segments_frame` (hu, high_level, first_position, last_position,
        maximal_visit_id).
    """
    traces = split_traces(
        relations, maximal_visits, location, handling_units, storage_high_levels
    )
    return segments_frame((t.hu, s) for t in traces for s in segment_trace(t, strategy))


def derive_mapping_set(
    relations: pl.DataFrame | pl.LazyFrame,
    location: str = "loc",
    agg: Mapping[str, str] | None = None,
    vehicles: Collection[str] = (),
    kappa: int = 0,
    processing: Collection[str] | None = None,
    strategy: StrategyLike = "S1",
    storage_units: Collection[str] = (),
    ignore_vehicles: bool = False,
    count_timestamps: bool = False,
    max_excursion_duration: timedelta | None = None,
) -> MappingAnalysis:
    """V_max and V_map, in one call.

    Args:
        relations: One row per hu-event relation (as for `visits.pipeline.analyse_visits`).
        location: Column of loc (null = ⊥).
        agg: Location mapping L -> HL (partial, completed by identity); None = identity.
        vehicles: The set V.
        kappa: κ_max (see `derive_maximal_visits`).
        processing: The processing operations P as event ids (AS4 order, strategies); None = T.
        strategy: A key of `strategies.STRATEGIES` ("S1" to "S5"; default "S1", earlier wins), a local rule,
            or a strategy object (custom: `optimal.lexicographic`, `optimal.weighted`; the archived S6:
            `archive.visit_mapping.strategies.domain_knowledge()`).
        storage_units: The set W; only used by the storage tie-break of the archived S6 (criterion
            n_storage_stay_relations).
        ignore_vehicles: DD-V2 for the maximal visits.
        count_timestamps: DD-V1 for the maximal visits: κ limits distinct timestamps instead of events.
        max_excursion_duration: Δ_max for the maximal visits, only in addition to κ; None = no limit.

    Returns:
        MappingAnalysis: All frames, collected.
    """
    rel, visits = derive_maximal_visits(
        relations,
        location,
        agg,
        kappa,
        vehicles,
        ignore_vehicles,
        processing,
        max_excursion_duration=max_excursion_duration,
        count_timestamps=count_timestamps,
    )
    rel = add_mapping_inputs(rel, vehicles, processing, location)
    if isinstance(rel, pl.LazyFrame):
        rel, visits = pl.collect_all([rel, visits])
    segments = map_traces(
        rel,
        visits,
        strategy,
        location,
        storage_high_levels=storage_high_levels(storage_units, agg),
    )
    mapping = mapping_visits(rel, segments)
    return MappingAnalysis(rel, visits, mapping, strategy_name(strategy))


def analyse_mapping(
    analysis: MappingAnalysis,
    location: str = "loc",
    vehicles: Collection[str] = (),
    processing: Collection[str] | None = None,
    storage_units: Collection[str] = (),
    with_waiting_times: bool = True,
    **waiting_options,
) -> VisitAnalysis:
    """Properties, shifts, dwell times and waiting times of a mapping set, in one call.

    The same as for the maximal visits (`visits.pipeline.analyse_visit_set`), run on V_map.

    Args:
        analysis: Output of `derive_mapping_set`.
        location: Column of loc.
        vehicles: The set V.
        processing: The processing operations P as event ids; None = T.
        storage_units: The set W.
        with_waiting_times: Also compute the waiting times (default True).
        **waiting_options: Further options of `waiting_times.pipeline.analyse_waiting_times`.

    Returns:
        VisitAnalysis: All frames for the visits of the mapping set.
    """
    return analyse_visit_set(
        analysis.relations,
        analysis.mapping,
        location,
        vehicles,
        processing,
        storage_units,
        with_waiting_times,
        **waiting_options,
    )
