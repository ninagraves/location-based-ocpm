# Visit mapping sets

Status: implemented in the backend package and demoed in `notebooks/visit_mapping.ipynb`; not used by any page yet.
Concept: `overview/concepts/Visits/Visit mapping.md` (outside this repo), sections "Visit Mapping", "Approach", "Guarantees" and "Strategies" (S1, S2; positions in the sweep $i$); S3 to S5 and the reasoning in the working note `claude_notes/visit-mapping-sets.md`, sections 3 to 5.
S6 (integrating domain knowledge), the evaluation metrics of mapping sets and the agreement under $vl_{\mathcal{V}}$ are archived (`docs/archive/visit-mapping-metrics.md`).
Code: `backend-modules/location-ocpm/src/ocelescope_module_location_based_ocpm/visit_mapping/` (paths below are relative to it).
Tests: `backend-modules/location-ocpm/tests/test_visit_mapping.py` (extended running example and extra traces, `data/mapping_example/`).
Input: the maximal visits (`docs/resources/visits.md`).

## 1. What it shows

A **mapping set** $\mathcal{V}_{map}$: visits that are disjoint and covering, i.e. every hu-event relation lies in exactly one visit.
Per handling unit it is a segmentation of its trace into consecutive visits, a **visit sequence**; consecutive visits have different high-level locations.
A **strategy** decides which segmentation is taken (S1 to S5, or your own).
The **visit mapping** $vl_{\mathcal{V}}$ of a mapping set is the location function that gives every relation the high-level location of its visit.

## 2. How it is calculated

| Step | File, function | Output |
|---|---|---|
| Maximal visits | `visits/maximal.py`, `derive_maximal_visits` | relations with position, high_level, visit_id; $\mathcal{V}_{max}$ |
| Inputs of the strategies | `traces.py`, `add_mapping_inputs` | on_vehicle ($loc \in V$), is_processing_event ($e \in P$) |
| One trace per hu | `traces.py`, `split_traces`, `storage_high_levels` | `Trace` (lists by 0-based position, $m(i)$ per position) |
| Local strategies | `sweep.py`, `sweep_trace(trace, rule)` | segments; the rule decides absorb/split per excursion |
| Global strategies | `optimal.py`, `optimal_segmentation(trace, strategy)` | the best segmentation by criteria (dynamic programme) |
| Choosing a strategy | `strategies.py`, `resolve_strategy`, `segment_trace` | key, rule or strategy object → segments |
| Segments frame | `segments.py`, `segments_frame` | hu, high_level, first/last position (from 1), maximal_visit_id |
| Visits table | `segments.py`, `mapping_visits` | the columns of the maximal visits (events, times, duration, counts, interrupted) |
| Visit mapping | `visits/visit_location.py`, `visit_location` | $vl_{\mathcal{V}}$ per relation |
| All | `pipeline.py`, `derive_mapping_set`, `map_traces` | `MappingAnalysis` |
| Properties, shifts, dwell and waiting times on V_map | `pipeline.py`, `analyse_mapping` | `VisitAnalysis` of `visits.pipeline.analyse_visit_set` |
| Files | `mapping_files.py`, `save_mapping`, `load_mapping` | `visit_mapping_level_{k}_kappa_{κ}_{strategy}.csv` |

**The sweep** (local strategies; working note 3.3): start at $i = 1$; take the maximal visit $m(i)$ at the relation's own high-level location and walk along it from $i$; at each excursion $\xi$ of $m(i)$ after $i$, the rule decides absorb (continue) or split (stop before $\xi$); output the segment and continue after it.
The excursions $\Xi(m)$ of every maximal visit come from the shared excursion table (`visits.excursions.excursions`, `docs/resources/visit-properties.md`), stored in `MaximalVisit.excursions` by `split_traces`.
Every result is disjoint and covering, and every mapping set is the result of some decision sequence (working note 4.3).
A rule gets a `SweepStep`: trace, current visit $m(i)$, entry $i$, start and end of $\xi$, its positions and its inner visits $\{m(e) \mid e \in \xi\}$.

| key | strategy | rule / criteria |
|---|---|---|
| S1 | earlier wins | absorb always (`earlier_wins`) |
| S2 | absorb never | split always (`absorb_never`): the uninterrupted runs, $\mathcal{V}_{max}$ at κ = 0 |
| S3 | vehicle-only | absorb iff all relations of $\xi$ are on vehicles (`vehicle_only`) |
| S4 | no vehicle absorption (Nina, 2026-11-29) | a vehicle-only current visit (all its own relations on vehicles, `Trace.vehicle_only`) never absorbs (split); otherwise the rule of the base strategy (`no_vehicle_absorption(base)`, default base S1; with base S5 the DP allows a vehicle-only visit only its shortest end, `GlobalStrategy.vehicle_visits_never_absorb`). The former S4 "later wins" stays a rule (`sweep.later_wins`), used by the archive |
| S5 | cost-optimal | weighted: n_visits + λ · n_nonconforming (`cost_optimal(lam=0.5)`) |

**Global strategies** (`optimal.py`): among all segmentations, the best one by criteria that are sums over the visits, so a dynamic programme over the positions finds it: $g(i) = \text{best}_{q}\,(c([i, q]) \oplus g(q + 1))$ over valid segments $[i, q]$ (inside $m(i)$, ending at its $hl$, neighbours not at its $hl$).
Criteria (`CRITERIA`; per segment, with a direction):

| key | per segment | direction |
|---|---|---|
| n_visits | 1 | min |
| n_stays | 1 if it is a stay (has a stop) | min |
| n_vehicle_visits | 1 if vehicle or transferring visit | min |
| n_nonconforming | relations not at its $hl$ | min |
| n_conforming_processing | processing relations at its $hl$ | max |
| n_storage_stay_relations | its relations, if it is a stay at a high-level location with a storage unit ($\{agg(w) \mid w \in W\}$; used by the archived S6) | max |
| duration_sq | $d^2$ in hours² ($d$ = time(exit event) − time(first event)) | max |

Combined lexicographically (`lexicographic(criteria, no_sacrifice_to_vehicles)`: compared in order) or weighted (`weighted(weights, no_sacrifice_to_vehicles)`: sum of weight × criterion, signed by its direction).
Hard rule `no_sacrifice_to_vehicles`: a visit at $hl \in HL$ without stops must be a vehicle visit (a transferring visit is infeasible); the uninterrupted runs are always feasible.
Ties: the segmentation whose first visit is longest, then the next (S1-like, "longer earlier visits first").

**Kinds of a visit**: ⊥ visit ($hl = \bot$); stay (a relation at $hl$ not on a vehicle); vehicle visit (all located relations on vehicles); transferring visit (otherwise). Same as `visits/shifts.py`.

**Visit mapping** $vl_{\mathcal{V}}$ (concept, "Visit Mapping": the mapping set "describes a visit-based location function"; `visits/visit_location.py`): every relation gets the $hl$ of the unique visit containing it, so $vl_{\mathcal{V}}(r) = \hat{hl}(r)$ iff $r$ is conforming; ⊥ relations in an excursion get the visit's $hl$, the relations of a ⊥ visit get ⊥.
It is only defined for disjoint and covering sets: `visit_location` raises a `ValueError` otherwise (e.g. for $\mathcal{V}_{max}$, where (e8, b1) lies in $m_2$ (A) and $m_4$ (T)).

Complexity: the sweep is linear per trace; the dynamic programme tries all ends inside $m(i)$ for every start $i$, each segment counted in linear time (straightforward version, Nina's rule: modular first; with prefix sums it becomes linear). Both loop over the traces in Python.

Decisions taken in the implementation:
- The default strategy is S1 (the concept: "parameter-free; the natural default").
- S5: λ = 0.5 by default (Nina, 2026-11-02, before 1); with the S1-like tie-break (longer earlier visits first) it gives the same optima as λ = 0, i.e. exactly S1 on the running example (ties in b7, b8).
- The kinds of visits (stay, vehicle, transferring, ⊥) and trivial come from `visits.properties` and are the same for every visit set.
- The visits table of a mapping set is built by `visits.maximal.visit_table`, the same function as for the maximal visits.
- ⊥ relations do not make a visit a transferring visit (they are not located); a ⊥ visit is its own kind and never infeasible.
- Durations of criteria are in hours (`duration_sq`); for weighted strategies the weights have to take this unit into account.

## 3. Example

Extended running example (`data/mapping_example/`, κ = 3, $V = \{T\}$, $W = \{B1\}$, $P = \{e1, e3, e4, e15, e22, e26, e35\}$):
- Nina's targets: b1 (A e3–e11) (T e13–e14); b2 (A e3–e11) (B e12–e15); b4 (B e15–e21); s2 (A e22–e26); b6 (A e26–e30); b7 (A e26–e33) (B e34) or (A e26) (B e31–e34); b8 (A e35–e37) (T e38) (B e39–e41).
- S1 (= S5 with λ = 0.5) misses only b8: (A e35–e40) (B e41); the former S4 "later wins" (now `later_wins`) misses b1 ((A e3–e5) (B e7) (T e8–e14)) and b8 ((A e35) (B e36–e41)); S3 hits only b2; S2 none.
- S5 with λ ∈ [1.1, 1.4] misses only b6 ((A e26) (T e27–e29) (A e30)), with λ ≤ 1 only b8.

## 4. Filtering

None (not on a page yet).

## 5. Settings

Parameters of `derive_mapping_set`:
- `strategy` (default `"S1"`): `"S1"` to `"S5"`, a rule (a function `SweepStep -> bool`), or a `GlobalStrategy` (`lexicographic`, `weighted`, `cost_optimal(lam)`).
- `kappa`, `agg`, `vehicles`, `processing`, `ignore_vehicles`: as for the maximal visits.
- `count_timestamps`: as for the maximal visits.
- `storage_units` ($W$): only for the criterion n_storage_stay_relations (the storage tie-break of the archived S6).

## 6. Where it lives in the code

See the table in section 2; every function has a docstring with its parameters and return value.
`MappingAnalysis` holds relations, maximal_visits, mapping and the strategy's name.
The mapping visits have the columns of the maximal visits, so `visits.maximal.visit_relations`, `visits.shifts` and `waiting_times.analyse_waiting_times` work on them; `analyse_mapping` runs all of them, plus the properties and dwell times, in one call.

## 7. How to change it

- **A new local strategy**: write a rule `def rule(step: SweepStep) -> bool` and pass it as `strategy`, or add it to `strategies.STRATEGIES`.
- **A new criterion**: add a `Criterion` to `optimal.CRITERIA` (a function of `SegmentStats`, a direction, a description); if it needs more counts, add them to `SegmentStats` and `segment_stats`.
- **Other weights for S5**: `strategies.DEFAULT_LAMBDA`, or a custom strategy.
- **Another tie-break**: the comparison in `optimal.optimal_segmentation` (ends are tried longest first, only a strictly better cost replaces).
- **Bringing back S6 or the metrics**: `docs/archive/visit-mapping-metrics.md`.
- **Faster global strategies**: prefix counts per maximal visit in `segment_stats`, so each segment costs O(1).
- After a change: `uv run pytest`, re-run `notebooks/visit_mapping.ipynb`, adapt `tests/test_visit_mapping.py`.

## 8. Alternatives

- **Iterating drop and cut operations on visit sets**: hard to define after a cut and no argument that it terminates (working note 3.1); the sweep needs neither.
- **Only weighted strategies** (S5): no λ hits all of Nina's targets (b6 needs λ < 1, b8 λ > 1, also with separate weights for vehicles); what separates b6 from b8 is the structure, which the archived lexicographic S6 captured.
- **Enumerating all segmentations**: exponential; the dynamic programme gives the same optimum (tested against brute force on all example traces).
