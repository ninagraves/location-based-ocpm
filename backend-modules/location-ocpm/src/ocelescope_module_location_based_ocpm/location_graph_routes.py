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
from ocelescope_module_location_based_ocpm.location_graph.example_traces import (
    object_traces_figure,
    visit_traces_figure,
    visiting_handling_units,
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


#: Default number of example handling units; at most this many are drawn.
DEFAULT_EXAMPLES = 5
MAX_EXAMPLES = 15
#: Handling units offered as choices (most visits first).
MAX_CHOICES = 500


class ExampleTracesRequest(BaseModel):
    """Settings of the example traces of a location.

    Attributes:
        high_level: The selected location (None = ⊥).
        view: "objects": the whole object traces of the handling units with their visits; "visits": only their
            visits to the location, one row per visit.
        handling_units: The handling units to show; empty = the `DEFAULT_EXAMPLES` with the most visits to it.
        axis: x axis: "trace position", "event order" or "time".
    """

    high_level: str | None
    view: Literal["objects", "visits"] = "objects"
    handling_units: list[str] = Field(default_factory=list)
    axis: Axis = "trace position"


class ExampleHandlingUnit(BaseModel):
    """A handling unit visiting the location and its number of visits there."""

    hu: str
    object_type: str | None = None
    visits: int


class ExampleTraces(BaseModel):
    """The example traces (Plotly figure), the handling units shown and the choices."""

    figure: dict
    handling_units: list[str]
    choices: list[ExampleHandlingUnit]
    n_visiting: int
    notes: list[str]
    max_handling_units: int = MAX_EXAMPLES


@router.post("/{ocel_id}/location-graph/example-traces", operation_id="getLocationExampleTraces")
def get_example_traces(
    ocel_id: str, derivation: CurrentDerivation, state: State, request: ExampleTracesRequest
) -> ExampleTraces:
    """Object traces or visit traces of handling units visiting one location, events coloured by location."""
    del derivation
    results, _ = _results(state, ocel_id)
    visiting = visiting_handling_units(results, request.high_level)
    if visiting.height == 0:
        raise HTTPException(status_code=404, detail=f"No visits to {request.high_level or BOTTOM}.")
    notes = []
    known = set(visiting["hu"].to_list())
    units = [hu for hu in dict.fromkeys(request.handling_units) if hu in known]
    if len(units) < len(set(request.handling_units)):
        notes.append("Some of the chosen handling units do not visit this location and are left out.")
    if not units:
        units = visiting["hu"].head(DEFAULT_EXAMPLES).to_list()
    if len(units) > MAX_EXAMPLES:
        notes.append(f"Showing the first {MAX_EXAMPLES} of {len(units)} handling units.")
        units = units[:MAX_EXAMPLES]
    if request.view == "objects":
        figure = object_traces_figure(results, units, request.axis)
    else:
        figure = visit_traces_figure(results, request.high_level, units, request.axis)
    return ExampleTraces(
        figure=json.loads(figure.to_json()),
        handling_units=units,
        choices=[ExampleHandlingUnit(**row) for row in visiting.head(MAX_CHOICES).iter_rows(named=True)],
        n_visiting=visiting.height,
        notes=notes,
    )
