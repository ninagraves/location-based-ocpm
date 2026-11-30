"""API routes of the page "Location graph" (documented in `docs/pages/location-graph.md`).

The page shows the directly-follows graph of the visit-location sequences of V_map (the visits of the settings bar,
computed in the background, `visit_jobs.py`); clicking a location shows the DFG of its visits and its profile.
The graphs reuse the machinery and the request of the DFG page (`dfg.graph.DfgRequest`): object types, variants,
selected nodes (here: locations, or activities in the visit DFG) and event categories; the page applies the arc
settings itself. Frames, traces and answers are cached per derivation key and visit key (`dfg_routes._cached`).
"""

import json
from collections import OrderedDict

from fastapi import APIRouter, HTTPException
from ocelescope_backend.app.dependencies import ApiOcel
from typing import Literal

from pydantic import BaseModel, Field

from ocelescope_module_location_based_ocpm import visit_jobs
from ocelescope_module_location_based_ocpm.configuration_routes import (
    CurrentDerivation,
    State,
)
from ocelescope_module_location_based_ocpm.dfg.graph import (
    DfgRequest,
    DirectlyFollowsGraph,
    LogFrames,
    directly_follows_graph,
    resolve_selection,
    selected_traces,
)
from ocelescope_module_location_based_ocpm.dfg_routes import _cached, _frames_for, request_key
from ocelescope_module_location_based_ocpm.derivation import columns as c
from ocelescope_module_location_based_ocpm.dfg.categories import CATEGORIES, event_categories
from ocelescope_module_location_based_ocpm.instance_routes import ObjectTrace, TraceCategory, TraceEvent
from ocelescope_module_location_based_ocpm.instances.object_graph import object_frames
from ocelescope_module_location_based_ocpm.location_graph.example_visits import (
    DEFAULT_VARIANTS,
    MAX_VARIANTS,
    variant_label,
    variant_locations_figure,
    variant_object_traces,
    visit_variants,
)
from ocelescope_module_location_based_ocpm.location_graph.profile import (
    location_profile,
)
from ocelescope_module_location_based_ocpm.location_graph.sequences import (
    BOTTOM,
    DEFAULT_UNLOCATED,
    Unlocated,
    location_graph_frames,
    visit_location_sequences,
    visit_occurrences,
)
from ocelescope_module_location_based_ocpm.location_graph.visit_dfg import (
    visit_dfg_frames,
    visit_relations_at,
)
from ocelescope_module_location_based_ocpm.visit_jobs import VisitResults
from ocelescope_module_location_based_ocpm.visits import columns as v
from ocelescope_module_location_based_ocpm.visits.trace_figure import Axis
from ocelescope_module_location_based_ocpm.visit_routes import visits_or_error

router = APIRouter()

_frames: OrderedDict = OrderedDict()
_traces: OrderedDict = OrderedDict()
_graphs: OrderedDict = OrderedDict()


class LocationGraphRequest(DfgRequest):
    """Settings of the location graph: those of the DFG page (`activities` selects locations) and the treatment of
    unlocated relations.

    Attributes:
        unlocated: "drop" every handling unit with an unlocated relation (default), "project" the sequences on the
            located visits, or show unlocated visits as ⊥ ("bottom").
    """

    excluded_categories: list[str] = Field(default_factory=list)
    unlocated: Unlocated = DEFAULT_UNLOCATED


class LocationGraph(DirectlyFollowsGraph):
    """The location graph: a directly-follows graph whose activities are locations.

    Attributes:
        dropped_handling_units: Handling units left out by the treatment of unlocated relations.
        handling_units: Handling units in the graph (before the variant filter).
        visit_key: Key of the visits used (changes with the settings bar).
    """

    dropped_handling_units: int = 0
    handling_units: int = 0
    visit_key: str = ""


class VisitDfgRequest(DfgRequest):
    """Settings of the DFG of the visits to a location.

    Attributes:
        high_level: The selected location; None = ⊥.
        include_excursions: Keep the excursions and the events moving back into the location (default off).
    """

    high_level: str | None
    include_excursions: bool = False


class VisitDfg(DirectlyFollowsGraph):
    """The DFG of the visits to a location: its objects are the visits ("c1 · v2"), of their handling unit's type."""

    high_level: str | None = None
    visits: int = 0


def _visit_key(state, ocel_id: str) -> str:
    """Key of the current visits (derivation and visit settings)."""
    job = visit_jobs.job_for(state, ocel_id)
    return job.key if job is not None else ""


def _graph_of(frames_key: tuple, frames: LogFrames, request: DfgRequest) -> DirectlyFollowsGraph:
    """The graph of cached frames for a request, with all arcs of the included traces (the page applies the arc
    settings), cached by frames key and request."""

    def compute() -> DirectlyFollowsGraph:
        selection = resolve_selection(request, frames.objects, frames.handling_units.to_list())
        present = set(frames.objects["object_type"].unique().to_list())
        selection = [s for s in selection if s.object_type in present]
        types = tuple(sorted(s.object_type for s in selection))
        traces = _cached(_traces, (frames_key, types), lambda: selected_traces(frames, types))
        all_arcs = [s.model_copy(update={"arc_threshold": 100.0, "arc_count": None}) for s in selection]
        return directly_follows_graph(frames, all_arcs, traces, request.activities, stay=False, excluded_categories=request.excluded_categories)

    return _cached(_graphs, (frames_key, request_key(request)), compute)


def _results(state, ocel_id: str) -> tuple[VisitResults, str]:
    """The visits (waiting for them if needed) and their key."""
    results = visits_or_error(state, ocel_id)
    return results, _visit_key(state, ocel_id)


@router.post("/{ocel_id}/location-graph", operation_id="getLocationGraph")
def get_location_graph(
    ocel_id: str, derivation: CurrentDerivation, state: State, request: LocationGraphRequest
) -> LocationGraph:
    """The directly-follows graph of the visit-location sequences of V_map (one node per location, ⊥ = unlocated)."""
    del derivation  # only makes sure the visits belong to the current log version
    results, key = _results(state, ocel_id)
    frames_key = ("graph", key, request.unlocated)

    def frames() -> tuple[LogFrames, int, int]:
        sequences = visit_location_sequences(results.resolved.visits, results.mapping.relations, request.unlocated)
        occurrences = visit_occurrences(sequences, results.resolved.visits, results.resolved.visit_relations)
        return location_graph_frames(sequences, occurrences), len(sequences.dropped), sequences.steps["hu"].n_unique()

    built, dropped, units = _cached(_frames, frames_key, frames)
    graph = _graph_of(frames_key, built, request.model_copy(update={"excluded_categories": []}))
    return LocationGraph(**graph.model_dump(), dropped_handling_units=dropped, handling_units=units, visit_key=key)


@router.post("/{ocel_id}/location-graph/visits", operation_id="getVisitDfg")
def get_visit_dfg(
    ocel_id: str, ocel: ApiOcel, derivation: CurrentDerivation, state: State, request: VisitDfgRequest
) -> VisitDfg:
    """The DFG of the visits of V_map to one location: one object per visit, its relations (or its low-level location
    runs, `nodes: "locations"`) as its trace; objects of other types involved in the events appear as circles."""
    results, key = _results(state, ocel_id)
    nodes = "activities" if request.nodes == "activities" else "locations"
    frames_key = ("visits", key, request.high_level, request.include_excursions, nodes)

    def frames() -> tuple[LogFrames, int]:
        rows = visit_relations_at(results.resolved, request.high_level, request.include_excursions)
        log = _frames_for(state.cache[ocel_id].key, ocel, derivation, "activities", derivation.loc)
        return visit_dfg_frames(derivation, rows, nodes, log.e2o), rows["visit_object"].n_unique()

    built, n_visits = _cached(_frames, frames_key, frames)
    if n_visits == 0:
        raise HTTPException(status_code=404, detail=f"No visits to {request.high_level or BOTTOM}.")
    graph = _graph_of(frames_key, built, request)
    return VisitDfg(**graph.model_dump(), high_level=request.high_level, visits=n_visits)


class ProfileChart(BaseModel):
    """A chart of the location profile: id, title, description and the Plotly figure (`data`, `layout`)."""

    id: str
    title: str
    description: str
    figure: dict


class LocationKeyNumbers(BaseModel):
    """Key numbers of a location (`location_graph.profile.key_numbers`); durations in seconds."""

    n_visits: int
    n_handling_units: int
    n_interrupted: int
    n_excursions: int
    n_internal_shifts: int
    n_external_shifts: int
    native_share: float | None = None
    median_duration: float | None = None
    mean_duration: float | None = None


class LocationProfile(BaseModel):
    """The profile of a location: key numbers and charts."""

    high_level: str | None
    key_numbers: LocationKeyNumbers
    charts: list[ProfileChart]


class LocationProfileRequest(BaseModel):
    """The selected location (None = ⊥)."""

    high_level: str | None


@router.post("/{ocel_id}/location-graph/profile", operation_id="getLocationProfile")
def get_location_profile(
    ocel_id: str, derivation: CurrentDerivation, state: State, request: LocationProfileRequest
) -> LocationProfile:
    """Key numbers and charts of the visits of V_map to one location."""
    del derivation
    results, _ = _results(state, ocel_id)
    agg = results.inputs.agg or {}
    vehicles = {agg.get(vehicle, vehicle) for vehicle in results.inputs.vehicles}
    numbers, charts = location_profile(results.resolved, results.mapping.relations, request.high_level, vehicles)
    if numbers["n_visits"] == 0:
        raise HTTPException(status_code=404, detail=f"No visits to {request.high_level or BOTTOM}.")
    return LocationProfile(
        high_level=request.high_level,
        key_numbers=LocationKeyNumbers(**numbers),
        charts=[ProfileChart(id=i, title=t, description=desc, figure=json.loads(f.to_json())) for i, t, desc, f in charts],
    )


class ExampleVisitsRequest(BaseModel):
    """Settings of the example visits (`location_graph.example_visits`).

    Attributes:
        high_level: The location (None = ⊥); ignored with `all_locations`.
        all_locations: The visits to all locations (Visits page); the location is then part of the variant.
        view: "locations": relations coloured by their location with the high-level ribbon (Plotly figure);
            "activities": the events as chevrons with their activity and the other objects involved.
        axis: x axis of the "locations" view: "trace position", "event order" or "time".
        excluded_categories: Deselected event categories of the "activities" view (`dfg.categories.CATEGORIES`).
        variants: How many of the most frequent variants are shown (default 5, Nina 2026-11-30).
    """

    high_level: str | None = None
    all_locations: bool = False
    view: Literal["locations", "activities"] = "locations"
    axis: Axis = "trace position"
    excluded_categories: list[str] = Field(default_factory=list)
    variants: int = Field(default=DEFAULT_VARIANTS, ge=1, le=MAX_VARIANTS)


class ExampleVariant(BaseModel):
    """A shown visit variant: its rank, location, frequency, activities and the visit that shows it."""

    rank: int
    label: str
    high_level: str | None = None
    count: int
    share: float
    activities: list[str]
    hu: str
    object_type: str | None = None
    visit_object: str


class ExampleVisits(BaseModel):
    """The most frequent visit variants and their visits in the chosen view."""

    variants: list[ExampleVariant]
    n_visits: int
    n_variants: int
    figure: dict | None = None
    traces: list[ObjectTrace] = Field(default_factory=list)
    categories: list[TraceCategory] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


@router.post("/{ocel_id}/location-graph/example-visits", operation_id="getExampleVisits")
def get_example_visits(
    ocel_id: str, ocel: ApiOcel, derivation: CurrentDerivation, state: State, request: ExampleVisitsRequest
) -> ExampleVisits:
    """The most frequent visit variants of a location (or of all locations), each shown by its earliest visit."""
    results, key = _results(state, ocel_id)
    where = None if request.all_locations else request.high_level
    variants = _cached(_traces, ("variants", key, request.all_locations, where), lambda: visit_variants(results, where, request.all_locations))
    if variants.n_visits == 0:
        raise HTTPException(status_code=404, detail=f"No visits to {request.high_level or BOTTOM}.")
    shown = variants.variants.head(request.variants)
    rows = [
        ExampleVariant(label=variant_label(r), **{k: r[k] for k in ("rank", "high_level", "count", "share", "activities", "hu", "object_type", "visit_object")})
        for r in shown.iter_rows(named=True)
    ]
    response = ExampleVisits(variants=rows, n_visits=variants.n_visits, n_variants=variants.variants.height)
    if request.view == "locations":
        response.figure = json.loads(variant_locations_figure(results, shown, request.axis).to_json())
        return response
    events = derivation.events.select(c.EVENT, c.IS_MOVEMENT, c.IS_TRANSFORMATION, c.IS_PROCESSING, c.ULOC)
    categories = _cached(_traces, ("categories", key), lambda: event_categories(events, derivation.context.vehicles, derivation.context.storage_units))
    frames = _cached(_traces, ("object frames", key), lambda: object_frames(ocel))
    traces = variant_object_traces(results, shown, frames, categories, request.excluded_categories)
    by_row = {row: rows_ for (row,), rows_ in traces.events.partition_by(c.HU, as_dict=True, maintain_order=True).items()}
    subtitle = {variant_label(r): f"{r['visit_object']}{f' at {r[v.HIGH_LEVEL]}' if request.all_locations else ''}" for r in shown.iter_rows(named=True)}
    response.traces = [
        ObjectTrace(
            hu=total[c.HU],
            object_type=total[c.OBJECT_TYPE],
            n_events=total["n_events"],
            subtitle=subtitle.get(total[c.HU]),
            events=[TraceEvent(**e) for e in by_row[total[c.HU]].drop(c.HU, c.OBJECT_TYPE).to_dicts()] if total[c.HU] in by_row else [],
        )
        for total in traces.totals.to_dicts()
    ]
    response.categories = [
        TraceCategory(key=k, label=label, events=traces.categories[k], selected=k not in request.excluded_categories)
        for k, label in CATEGORIES.items()
    ]
    response.notes = traces.notes
    return response
