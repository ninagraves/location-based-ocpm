"""API routes of the visits (V_max and V_map of the settings bar, `visit_jobs.py`).

- `GET /{ocel_id}/visits/status`: state of the background computation (settings bar, pages that show visits).
- `GET /{ocel_id}/instances/visits`: the visits of one handling unit, for its unfolded row of the HU profile.
- `POST /{ocel_id}/instances/visit-traces`: the visit traces of the selected handling units (Plotly figure).
- `GET /{ocel_id}/visits/overview`: key numbers, locations and charts of the page "Visits" (`visit_overview.py`).

The routes that need the visits wait for the background computation if it is still running; only that request
waits. Documented in `docs/pages/settings-bar.md` (section "Visits") and `docs/pages/instances.md` (section "Visits").
"""

import json
from datetime import datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ocelescope_module_location_based_ocpm import visit_jobs
from ocelescope_module_location_based_ocpm.configuration_routes import (
    CurrentDerivation,
    State,
)
from ocelescope_module_location_based_ocpm.instances.visit_profile import (
    hu_visits,
    visit_trace_figure,
)
from ocelescope_module_location_based_ocpm import visit_overview
from ocelescope_module_location_based_ocpm.visit_jobs import VisitResults, VisitStatus
from ocelescope_module_location_based_ocpm.visits.trace_figure import Axis

router = APIRouter()

#: Most handling units drawn in one visit-trace figure.
MAX_TRACE_HANDLING_UNITS = 20


def visits_or_error(state, ocel_id: str) -> VisitResults:
    """The visits of the log's current derivation and settings (waits for the background computation).

    Args:
        state: The module state.
        ocel_id: Id of the log.

    Returns:
        VisitResults: The visits.

    Raises:
        HTTPException: 409 if no configuration is applied; 500 with the error if the computation failed.
    """
    try:
        return visit_jobs.current_visits(state, ocel_id)
    except LookupError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except Exception as e:  # the computation's own error, shown to the user
        raise HTTPException(status_code=500, detail=f"Computing the visits failed: {e}") from e


@router.get("/{ocel_id}/visits/status", operation_id="getVisitStatus")
def get_visit_status(ocel_id: str, derivation: CurrentDerivation, state: State) -> VisitStatus:
    """State of the visits of the log's current derivation and visit settings; starts them if needed, never waits.

    The dependency on the current derivation makes sure the status belongs to the log version shown.
    """
    del derivation
    return visit_jobs.visit_status(state, ocel_id)


class ResolvedVisitRow(BaseModel):
    """A visit of V_map of one handling unit (see `instances.visit_profile.hu_visits`)."""

    visit_id: int
    high_level: str | None = None
    first_event: str
    last_event: str
    entry_time: datetime | None = None
    exit_time: datetime | None = None
    duration: float | None = None
    n_relations: int
    n_at_location: int
    n_excursions: int = 0
    n_internal_shifts: int = 0
    n_external_shifts: int = 0
    kind: str | None = None
    maximal_visit_id: int | None = None
    locations: list[str | None] = Field(default_factory=list)


class MaximalVisitRow(BaseModel):
    """A visit of V_max of one handling unit, with the ids of the maximal visits it is contained in or overlaps."""

    visit_id: int
    high_level: str | None = None
    first_event: str
    last_event: str
    n_relations: int
    n_at_location: int
    interrupted: bool | None = None
    contained_in: list[int] = Field(default_factory=list)
    overlaps: list[int] = Field(default_factory=list)


class HuVisits(BaseModel):
    """The visits of one handling unit for its unfolded row: V_map (resolved) and V_max (maximal), in trace order."""

    hu: str
    resolved: list[ResolvedVisitRow]
    maximal: list[MaximalVisitRow]


@router.get("/{ocel_id}/instances/visits", operation_id="getHuVisits")
def get_hu_visits(ocel_id: str, derivation: CurrentDerivation, state: State, hu: str) -> HuVisits:
    """The visits of one handling unit (V_max and V_map of the settings bar), for its unfolded row."""
    if derivation.handling_units.filter(derivation.handling_units["hu"] == hu).is_empty():
        raise HTTPException(status_code=404, detail=f"Not a handling unit of this log: {hu}.")
    results = visits_or_error(state, ocel_id)
    visits = hu_visits(results.maximal, results.resolved, hu)
    return HuVisits(
        hu=hu,
        resolved=[ResolvedVisitRow(**row) for row in visits["resolved"]],
        maximal=[MaximalVisitRow(**row) for row in visits["maximal"]],
    )


class VisitTracesRequest(BaseModel):
    """Settings of the visit-trace figure.

    Attributes:
        handling_units: The handling units, top to bottom (at most `MAX_TRACE_HANDLING_UNITS`).
        axis: x axis: "trace position", "event order" or "time".
        show_maximal: Draw the maximal visits (dashed outlines).
        show_resolved: Draw the resolved visits V_map (filled bars).
    """

    handling_units: list[str]
    axis: Axis = "trace position"
    show_maximal: bool = True
    show_resolved: bool = True


class VisitTracesResponse(BaseModel):
    """The visit traces as a Plotly figure (`data`, `layout`) and notes."""

    figure: dict
    notes: list[str]
    max_handling_units: int = MAX_TRACE_HANDLING_UNITS


@router.post("/{ocel_id}/instances/visit-traces", operation_id="getVisitTraces")
def get_visit_traces(
    ocel_id: str, derivation: CurrentDerivation, state: State, request: VisitTracesRequest
) -> VisitTracesResponse:
    """The visit traces of the selected handling units: relations at ℓ, high-level locations, V_max and V_map."""
    del derivation  # only makes sure the visits belong to the current log version
    if not request.handling_units:
        raise HTTPException(status_code=422, detail="No handling units given.")
    notes = []
    units = list(dict.fromkeys(request.handling_units))
    if len(units) > MAX_TRACE_HANDLING_UNITS:
        notes.append(f"Showing the first {MAX_TRACE_HANDLING_UNITS} of {len(units)} handling units.")
        units = units[:MAX_TRACE_HANDLING_UNITS]
    results = visits_or_error(state, ocel_id)
    known = set(results.mapping.relations["hu"].unique().to_list())
    missing = [hu for hu in units if hu not in known]
    if missing:
        notes.append(f"No relations (so no visits): {', '.join(missing)}.")
        units = [hu for hu in units if hu in known]
    if not units:
        raise HTTPException(status_code=422, detail="None of the handling units has relations.")
    inputs = results.inputs
    figure = visit_trace_figure(
        results.mapping.relations,
        results.maximal,
        results.resolved,
        units,
        inputs.location,
        inputs.agg,
        inputs.vehicles,
        inputs.storage_units,
        list(inputs.processing),
        request.axis,
        request.show_maximal,
        request.show_resolved,
    )
    return VisitTracesResponse(figure=json.loads(figure.to_json()), notes=notes)


class VisitKeyNumbers(BaseModel):
    """Key numbers of the visits (`visit_overview.key_numbers`); durations in seconds."""

    n_maximal: int
    n_visits: int
    n_handling_units: int
    visits_per_hu: float | None = None
    n_interrupted: int
    n_excursions: int
    n_internal_shifts: int
    n_external_shifts: int
    n_unlocated: int
    n_vehicle_only: int
    n_locations: int
    native_share: float | None = None
    median_duration: float | None = None
    mean_duration: float | None = None
    n_resolved_handling_units: int
    seconds: float


class VisitLocationRow(BaseModel):
    """A location of V_map (`visit_overview.location_table`); durations in seconds."""

    location: str
    visits: int
    handling_units: int
    median_duration: float | None = None
    mean_duration: float | None = None
    median_events: float | None = None
    interrupted_share: float | None = None
    excursions: int
    internal_shifts: int
    external_shifts: int
    vehicle_only_share: float | None = None
    processing_share: float | None = None
    maximal_visits: int


class OverviewChart(BaseModel):
    """A chart of the page "Visits": id, title, description and the Plotly figure (`data`, `layout`)."""

    id: str
    title: str
    description: str
    figure: dict


class VisitOverview(BaseModel):
    """The page "Visits": key numbers, one row per location, charts."""

    key_numbers: VisitKeyNumbers
    locations: list[VisitLocationRow]
    charts: list[OverviewChart]


@router.get("/{ocel_id}/visits/overview", operation_id="getVisitOverview")
def get_visit_overview(ocel_id: str, derivation: CurrentDerivation, state: State) -> VisitOverview:
    """Key numbers, locations and charts of the visits of the settings bar (waits for them)."""
    del derivation
    results = visits_or_error(state, ocel_id)
    return VisitOverview(
        key_numbers=VisitKeyNumbers(**visit_overview.key_numbers(results)),
        locations=[VisitLocationRow(**row) for row in visit_overview.location_table(results).iter_rows(named=True)],
        charts=[
            OverviewChart(id=i, title=t, description=d, figure=json.loads(f.to_json()))
            for i, t, d, f in visit_overview.overview_charts(results)
        ],
    )
