"""API route of the page "Directly-follows graph" (documented in `docs/pages/directly-follows-graph.md`).

The log's frames, the traces of a selection and the answers are cached (small LRU per process), keyed by the cache
key of the current derivation, so that moving a slider only reruns the cheap steps. Whenever a new derivation is
cached (a configuration applied, or recomputed after a filter change), the default graph is computed in the
background (`precompute_default_graph`), so the page opens without waiting (Nina, 2026-11-16).
With `nodes: "locations"` or `"high_level_locations"` the graph has the location runs of the handling units as nodes
(`dfg/location_runs.py`), at ℓ = loc^k or hl^k (chosen on the page, independent of the settings bar's Locations
switch; Nina, 2026-11-29); their frames are cached by derivation key and ℓ.
"""

import logging
import threading
from collections import OrderedDict
from collections.abc import Callable, Hashable
from typing import Literal, TypeVar

import polars as pl
from fastapi import APIRouter, HTTPException
from ocelescope import OCEL
from ocelescope_backend.app.dependencies import ApiOcel, ApiSession
from pydantic import BaseModel, Field

from ocelescope_module_location_based_ocpm.configuration_routes import ON_DERIVED, CurrentDerivation, State
from ocelescope_module_location_based_ocpm.derivation.pipeline import Derivation
from ocelescope_module_location_based_ocpm.dfg.export import dfg_resource, filtered_log, kept_event_ids
from ocelescope_module_location_based_ocpm.dfg.graph import (
    DfgArc,
    DfgRequest,
    DirectlyFollowsGraph,
    LogFrames,
    NodeKind,
    directly_follows_graph,
    included_traces,
    log_frames,
    resolve_selection,
    selected_traces,
)
from ocelescope_module_location_based_ocpm.dfg.location_runs import location_frames, location_runs
from ocelescope_module_location_based_ocpm.state import CachedDerivation

router = APIRouter()
logger = logging.getLogger(__name__)

#: Number of cached entries per cache (frames of logs; traces of selections; answers).
CACHE_SIZE = 4

T = TypeVar("T")
_frames: OrderedDict[str, LogFrames] = OrderedDict()
_location_frames: OrderedDict[tuple[str, str, str], LogFrames] = OrderedDict()
_traces: OrderedDict[tuple[str, tuple[str, ...]], pl.DataFrame] = OrderedDict()
_graphs: OrderedDict[tuple[str, str], DirectlyFollowsGraph] = OrderedDict()
#: Guards the caches; `_computing` holds one lock per key being computed, so that a request waits for a running
#: precomputation of the same key instead of computing it a second time.
_guard = threading.Lock()
_computing: dict[tuple[int, Hashable], threading.Lock] = {}


def _cached(cache: OrderedDict, key: Hashable, compute: Callable[[], T]) -> T:
    """Return `cache[key]`, computing and storing it first if missing; keep at most `CACHE_SIZE` entries.

    Thread-safe: a key is computed at most once at a time (a second caller waits for the first).

    Args:
        cache: The cache (least recently used first).
        key: The key.
        compute: Computes the value if it is missing.

    Returns:
        The cached value.
    """
    with _guard:
        if key in cache:
            cache.move_to_end(key)
            return cache[key]
        lock = _computing.setdefault((id(cache), key), threading.Lock())
    with lock:
        with _guard:
            if key in cache:
                cache.move_to_end(key)
                return cache[key]
        value = compute()
        with _guard:
            cache[key] = value
            while len(cache) > CACHE_SIZE:
                cache.popitem(last=False)
            _computing.pop((id(cache), key), None)
    return value


def request_key(request: DfgRequest) -> str:
    """The part of a request that changes the answer (the arc settings are applied in the browser), as text.

    Example: `DfgRequest()` and the page's default request (`toRequest(DEFAULT_STATE)`) give the same key.

    Args:
        request: The request.

    Returns:
        str: The key.
    """
    activities = {t: sorted(a) for t, a in sorted(request.activities.items())}
    variants = sorted((t.object_type, t.variant_threshold) for t in request.type_thresholds if t.variant_threshold is not None)
    types = sorted(request.object_types) if request.object_types is not None else None
    categories = sorted(request.excluded_categories) if request.nodes == "activities" else []
    overrides = sorted(request.category_overrides) if categories else []
    return repr((types, request.variant_threshold, variants, activities, categories, request.nodes, overrides))


def node_location(derivation: Derivation, nodes: NodeKind) -> str:
    """Column of ℓ for a location DFG: hl^k for `nodes: "high_level_locations"`, else loc^k.

    Without configured high-level locations hl^k is the identity, so both location kinds give the same graph
    (the page then disables "High-level locations").

    Args:
        derivation: The derivation.
        nodes: What the nodes are.

    Returns:
        str: The column.
    """
    return derivation.hl if nodes == "high_level_locations" and derivation.has_high_level else derivation.loc


def _frames_for(key: str, ocel: OCEL, derivation: Derivation, nodes: str, location: str) -> LogFrames:
    """The cached frames of the graph: of the log (activities) or of the location runs at ℓ (locations)."""
    frames = _cached(_frames, key, lambda: log_frames(ocel, derivation))
    if nodes == "activities":
        return frames
    processing = frames.processing.to_list()
    return _cached(
        _location_frames,
        (key, nodes, location),
        lambda: location_frames(
            location_runs(derivation.relations, location, processing, derivation.context.vehicles, derivation.loc),
            frames.objects,
        ),
    )


def _graph(key: str, ocel: OCEL, derivation: Derivation, request: DfgRequest, location: str | None = None) -> DirectlyFollowsGraph:
    """The answer to a request: the graph with all arcs of the included traces (cached).

    Args:
        key: Cache key of the derivation.
        ocel: The log.
        derivation: The derivation.
        request: The request.
        location: Column of ℓ for a location DFG (`node_location`); None = loc^k.

    Returns:
        DirectlyFollowsGraph: The graph (the page applies the arc settings).
    """
    location = location or derivation.loc
    frame_key = key if request.nodes == "activities" else f"{key}|{request.nodes}|{location}"

    def compute() -> DirectlyFollowsGraph:
        frames = _frames_for(key, ocel, derivation, request.nodes, location)
        selection = resolve_selection(request, frames.objects, frames.handling_units.to_list())
        types = tuple(sorted({s.object_type for s in selection} & set(frames.objects["object_type"].unique().to_list())))
        selection = [s for s in selection if s.object_type in types]
        traces = _cached(_traces, (frame_key, types), lambda: selected_traces(frames, types))
        # All arcs of the included traces: the page applies the arc settings itself (lib/dfgArcs.ts; Nina, 2026-11-15).
        all_arcs = [s.model_copy(update={"arc_threshold": 100.0, "arc_count": None}) for s in selection]
        return directly_follows_graph(
            frames,
            all_arcs,
            traces,
            request.activities,
            stay=False,
            excluded_categories=request.excluded_categories,
            category_overrides=request.category_overrides,
        )

    return _cached(_graphs, (frame_key, request_key(request)), compute)


def precompute_default_graph(ocel_id: str, open_ocel: Callable[[], OCEL], cached: CachedDerivation) -> None:
    """Compute frames, traces and the default graph of a new derivation (runs in a background thread).

    Args:
        ocel_id: Id of the log.
        open_ocel: Opens the log (closed again here).
        cached: The new derivation and its cache key.
    """
    try:
        ocel = open_ocel()
        try:
            _graph(cached.key, ocel, cached.derivation, DfgRequest())
        finally:
            ocel.close()
    except Exception:  # A failure here must not break anything: the page then computes the graph on request.
        logger.exception("Precomputing the directly-follows graph of %s failed", ocel_id)


ON_DERIVED.append(precompute_default_graph)


@router.post("/{ocel_id}/dfg", operation_id="getDirectlyFollowsGraph")
def get_directly_follows_graph(
    ocel_id: str, ocel: ApiOcel, derivation: CurrentDerivation, state: State, request: DfgRequest
) -> DirectlyFollowsGraph:
    """The directly-follows graph of the selected object types, projected on their selected activities and variant-filtered, with all arcs of the included traces (the page applies the arc settings)."""
    return _graph(state.cache[ocel_id].key, ocel, derivation, request, node_location(derivation, request.nodes))


class DfgSaveRequest(BaseModel):
    """What "Save to session" saves (Nina, 2026-11-16/19).

    Attributes:
        kind: "model" (Ocelescope's DirectlyFollowsGraph resource) or "log" (a new OCEL).
        name: Name in the session.
        request: The page's request (object types, variants, activities, event categories).
        arcs: For the model: the arcs to save, computed by the page (projected or as displayed).
        activities: For the log as displayed: the drawn activities (their events are kept); None = all events of the
            included traces (projected).
    """

    kind: Literal["model", "log"]
    name: str = ""
    request: DfgRequest = Field(default_factory=DfgRequest)
    arcs: list[DfgArc] = Field(default_factory=list)
    activities: list[str] | None = None


class DfgSaved(BaseModel):
    """A saved model or log.

    Attributes:
        id: Its id in the session (resource or OCEL).
        name: Its name.
        kind: "model" or "log".
        size: Edges of the model, or events of the log.
    """

    id: str
    name: str
    kind: Literal["model", "log"]
    size: int


@router.post("/{ocel_id}/dfg/save", operation_id="saveDirectlyFollowsGraph")
def save_directly_follows_graph(
    ocel_id: str, ocel: ApiOcel, derivation: CurrentDerivation, state: State, session: ApiSession, request: DfgSaveRequest
) -> DfgSaved:
    """Save the model (as Ocelescope's DirectlyFollowsGraph resource) or the log (as a new OCEL) to the session."""
    if request.kind == "model":
        resource = dfg_resource(request.arcs)
        name = request.name.strip() or "Directly-follows graph"
        return DfgSaved(id=session.add_resource(resource, name), name=name, kind="model", size=len(resource.edges))
    if request.request.nodes != "activities":
        raise HTTPException(status_code=422, detail="The log can only be saved from the activity graph (nodes: activities).")
    key = state.cache[ocel_id].key
    frames = _cached(_frames, key, lambda: log_frames(ocel, derivation))
    selection = resolve_selection(request.request, frames.objects, frames.handling_units.to_list())
    types = tuple(sorted({s.object_type for s in selection}))
    traces = _cached(_traces, (key, types), lambda: selected_traces(frames, types))
    steps = included_traces(
        frames,
        selection,
        traces,
        request.request.activities,
        request.request.excluded_categories,
        request.request.category_overrides,
    )
    events = kept_event_ids(steps.kept, request.activities)
    name = request.name.strip() or "DFG log"
    log = filtered_log(ocel, events)
    return DfgSaved(id=session.add_ocel(log, name, source_id=ocel_id), name=name, kind="log", size=len(events))
