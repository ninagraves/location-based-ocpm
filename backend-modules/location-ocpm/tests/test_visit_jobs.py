"""Visits of the settings bar: background computation (`visit_jobs.py`), DuckDB store, visit columns of the HU
profile and the visit routes (`visit_routes.py`).

Running example with its configuration file (`data/running_example/configuration.json`): A1, A2 -> A; B1 -> B;
T unmapped vehicle; defaults ℓ = loc, provided agg, κ_max = 2 (events), no Δ_max, S1 (λ = 0.75 for S5; S4 with base S1).
"""

import pytest
from conftest import example_config
from fastapi import HTTPException
from test_global_settings import context_config, session, state

from ocelescope_module_location_based_ocpm import configuration_routes as routes
from ocelescope_module_location_based_ocpm import (
    instance_routes,
    visit_jobs,
    visit_routes,
)
from ocelescope_module_location_based_ocpm.global_settings import (
    ExcursionDuration,
    GlobalSettings,
    SettingsUpdate,
    visit_settings,
)
from ocelescope_module_location_based_ocpm.instances.visit_profile import VISIT_COLUMNS
from ocelescope_module_location_based_ocpm.settings_routes import (
    get_settings,
    update_settings,
)


@pytest.fixture
def store(tmp_path, monkeypatch):
    """Write the DuckDB files into a temporary folder."""
    monkeypatch.setattr(visit_jobs, "STORE_DIR", tmp_path)
    return tmp_path


def ready(state, ocel_id="log") -> visit_jobs.VisitResults:
    """Wait for the background computation and return its results."""
    return visit_jobs.current_visits(state, ocel_id)


def test_defaults(context_config):
    settings = visit_settings(context_config, None)
    assert (settings.location_mode, settings.high_level, settings.kappa) == ("low", "provided", 2)
    assert not settings.count_timestamps and settings.max_excursion.limit() is None
    assert (settings.strategy, settings.base_strategy, settings.lam) == ("S1", "S1", 0.75)  # S1 since 2026-11-29
    assert visit_settings(example_config(), None).high_level == "identity"  # nothing provided


def test_excursion_duration_limit():
    assert ExcursionDuration(enabled=True, value=1.5, unit="h").limit().total_seconds() == 5400
    assert ExcursionDuration(enabled=False, value=3, unit="d").limit() is None


def test_applying_starts_the_visits_in_the_background(ocel, session, state, context_config, store):
    assert visit_jobs.visit_status(state, "log").state == "not_configured"
    assert routes.apply_config("log", context_config, ocel, session, state).applied
    assert state.visit_jobs["log"], "applying the configuration schedules the visits"
    results = ready(state)
    assert results.mapping.maximal_visits.height == 11 and results.mapping.mapping.height == 9
    results.store_written.result(timeout=60)  # the file follows in the background
    status = visit_jobs.visit_status(state, "log")
    assert status.state == "ready" and status.n_maximal == 11 and status.n_mapping == 9
    assert status.store and status.store.startswith(str(store))
    assert visit_jobs.read_store(results.store, "mapping_visits").height == 9
    assert visit_jobs.read_store(results.store, "maximal_visits").height == 11


def test_changing_visit_settings_recomputes_and_reuses(ocel, session, state, context_config, store):
    routes.apply_config("log", context_config, ocel, session, state)
    first = ready(state)
    first_key = visit_jobs.job_for(state, "log").key
    result = update_settings("log", SettingsUpdate(strategy="S2"), ocel, session, state)
    assert result.applied and get_settings("log", state).visits.strategy == "S2"
    s2 = ready(state)
    assert s2 is not first and s2.settings.strategy == "S2"
    # S2 (cut always) at κ_max = 2 gives more, shorter visits than S1.
    assert s2.mapping.mapping.height >= first.mapping.mapping.height
    update_settings("log", SettingsUpdate(strategy="S1"), ocel, session, state)
    assert visit_jobs.job_for(state, "log").key == first_key and ready(state) is first  # cached job reused


def test_kappa_zero_gives_the_maximal_runs(ocel, session, state, context_config, store):
    routes.apply_config("log", context_config, ocel, session, state)
    update_settings("log", SettingsUpdate(kappa=0), ocel, session, state)
    results = ready(state)
    assert results.mapping.maximal_visits.height == results.mapping.mapping.height  # no excursions: V_max is disjoint


def test_profile_gets_the_visit_columns_once_ready(ocel, session, state, context_config, store):
    routes.apply_config("log", context_config, ocel, session, state)
    derivation = routes.current_derivation("log", ocel, session, state)
    ready(state)
    query = instance_routes.ProfileQuery(sort_by="n_maximal_visits", descending=True, limit=50)
    page = instance_routes.get_hu_profile("log", derivation, state, query)
    assert page.visits.state == "ready"
    c1 = next(row for row in page.rows if row.hu == "c1")
    # c1: V_max = A (e3-e11), B (e7, contained in A), T (e8-e14, overlapping A); V_map = A (absorbing ⟨e7, e8⟩), T.
    assert (c1.n_maximal_visits, c1.n_contained_visits, c1.n_overlapping_visits) == (3, 1, 2)
    assert (c1.n_visits, c1.n_interrupted_visits, c1.n_excursions) == (2, 1, 1)
    assert c1.main_high_level == "A"
    assert {info.column for info in page.columns} >= set(VISIT_COLUMNS) - {"main_high_level"}


def test_profile_without_visits_ignores_visit_filters_and_sorting(ocel, session, state, context_config, store, monkeypatch):
    routes.apply_config("log", context_config, ocel, session, state)
    derivation = routes.current_derivation("log", ocel, session, state)
    monkeypatch.setattr(visit_jobs, "ready_visits", lambda *_: None)
    monkeypatch.setattr(visit_jobs, "visit_status", lambda *_: visit_jobs.VisitStatus(state="running"))
    query = instance_routes.ProfileQuery(
        sort_by="n_visits", filters=[instance_routes.ProfileFilter(column="n_visits", min=5)]
    )
    page = instance_routes.get_hu_profile("log", derivation, state, query)
    assert page.visits.state == "running" and page.total == derivation.handling_units.height
    assert [row.hu for row in page.rows] == sorted(row.hu for row in page.rows)
    assert all(row.n_visits is None for row in page.rows)


def test_hu_visits_route(ocel, session, state, context_config, store):
    routes.apply_config("log", context_config, ocel, session, state)
    derivation = routes.current_derivation("log", ocel, session, state)
    visits = visit_routes.get_hu_visits("log", derivation, state, "c1")
    assert [(v.high_level, v.first_event, v.last_event) for v in visits.resolved] == [("A", "e3", "e11"), ("T", "e13", "e14")]
    assert [v.high_level for v in visits.maximal] == ["A", "B", "T"]
    a, b, t = visits.maximal
    assert b.contained_in == [a.visit_id] and t.overlaps == [a.visit_id]
    with pytest.raises(HTTPException) as raised:
        visit_routes.get_hu_visits("log", derivation, state, "nobody")
    assert raised.value.status_code == 404


def test_visit_traces_route(ocel, session, state, context_config, store):
    routes.apply_config("log", context_config, ocel, session, state)
    derivation = routes.current_derivation("log", ocel, session, state)
    request = visit_routes.VisitTracesRequest(handling_units=["c1", "c2"])
    response = visit_routes.get_visit_traces("log", derivation, state, request)
    assert response.figure["data"] and not response.notes
    only_resolved = visit_routes.get_visit_traces(
        "log", derivation, state, request.model_copy(update={"show_maximal": False})
    )
    assert len(only_resolved.figure["layout"].get("shapes", [])) < len(response.figure["layout"].get("shapes", []))


def test_high_level_mode_lifts_vehicles(ocel, session, state, context_config, store):
    routes.apply_config("log", context_config, ocel, session, state)
    update_settings("log", SettingsUpdate(location_mode="high"), ocel, session, state)
    results = ready(state)
    assert results.inputs.agg is None and "T" in results.inputs.vehicles
    assert results.settings.location_mode == "high"


def test_settings_without_configuration():
    assert GlobalSettings().kappa == 2


def test_s4_with_a_base_strategy(ocel, session, state, context_config, store):
    """S4 (Nina, 2026-11-29) takes a base strategy for the decisions that are not about vehicle-only visits."""
    routes.apply_config("log", context_config, ocel, session, state)
    update_settings("log", SettingsUpdate(strategy="S4", base_strategy="S5"), ocel, session, state)
    results = ready(state)
    assert (results.settings.strategy, results.settings.base_strategy) == ("S4", "S5")
    assert visit_jobs.strategy_of(results.settings).name.startswith("S4 no vehicle absorption (base: S5")
