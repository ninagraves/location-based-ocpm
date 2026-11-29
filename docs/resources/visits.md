# Maximal visits

Status: implemented in the backend package and demoed in `notebooks/visits.ipynb`; not used by any page yet.
Concept: `overview/concepts/Visits/Deriving Visits.md` (outside this repo), sections "Deriving high-level location mapping", "Visit Definition" (with DD-V1 to DD-V4), "Excursions", "Deriving Maximal Visits" and "Visit duration".
Code: `backend-modules/location-ocpm/src/ocelescope_module_location_based_ocpm/visits/` (paths below are relative to it).
Tests: `backend-modules/location-ocpm/tests/test_visits.py` (running example and the edge-case example).
Built on the visits: properties of visits and visit sets, excursions and RQ-H1 (`docs/resources/visit-properties.md`), stops, transfers and shifts (`docs/resources/shifts.md`), waiting times (`docs/resources/waiting-times.md`), dwell times (`notebooks/dwell_times.ipynb`, `visits/dwell.py`), and disjoint mapping sets (`docs/resources/visit-mapping.md`). The visit overview is archived (`docs/archive/visit-overview.md`).

Not implemented (benched or discarded in the concept): cutting visits and excursions (Part B), the general marker/segment version (Part D), and the conditions on the visit itself of DD-V4 (maximum visit duration, maximum number of excursions, maximum time outside, maximum number of other high-level locations; open question to Nina, since cutting by them changes maximality).

## 1. What it shows

Per handling unit, its **maximal visits**: the stays at one high-level location $hl \in HL_\bot$, allowing excursions of at most $\kappa(hl)$ events ($\kappa(\bot) = 0$, DD-V3), optionally also limited in their number of distinct timestamps and in their duration (DD-V1).
Each visit has its first, last and exit event, entry and exit time, duration, number of events and relations, and whether it was interrupted (has an excursion).
Plus a flag: auto-completed locations whose name clashes with a provided high-level location.

## 2. How it is calculated

| Step | File, function | Output |
|---|---|---|
| Event order | `order.py`, `tie_rank`, `sort_by_seq` | AS4 group of each event for equal timestamps: 0 movement, 1 processing operation, 2 other |
| Trace positions | `maximal.py`, `add_trace_positions` (with `sequence.add_positions`) | position in $otrace(hu)$: time, then AS4 group, then event id |
| High-level locations | `context.py`, `add_high_level_locations` | $\widehat{hl}$ ($agg$ completed by identity) |
| Tolerance | `maximal.py`, `add_kappa` | $\kappa(\widehat{hl})$: $\kappa_{max}$ (always required), 0 for ⊥ |
| Gaps | `maximal.py`, `add_gaps` | $g_j$ per (hu, $hl$): the size of the excursion in between, in events ($p_j - p_{j-1} - 1$) or, with `count_timestamps`, in distinct timestamps of its events; with `ignore_vehicles` without relations on vehicles (DD-V2) |
| Excursion duration | `maximal.py`, `add_gap_measures` | per gap: $\Delta(\xi) = time(\sigma[p_j]) - time(\sigma[p_{j-1}+1])$ (`gap_duration`); 0 for an empty excursion |
| Visit ids | `maximal.py`, `add_visit_ids` | new visit iff gap null, gap $> \kappa$, or (if set, only at $hl \in HL$) gap_duration $>$ max_excursion_duration; cumulative sum numbers the visits |
| Visits | `maximal.py`, `maximal_visits` (intervals per visit id, then `visit_table`) | one row per visit: first, last and exit event, times, duration, counts, interrupted; `visit_table` builds the same table for any visit set |
| All visit steps | `maximal.py`, `derive_maximal_visits` | relations with visit ids, and the visits |
| Visit relations | `maximal.py`, `visit_relations` | one row per visit and $r \in R(\nu)$ (incl. excursions), at_location |
| Flag naming clash (F6) | `context.py`, `naming_clashes` | unmapped locations whose name is a high-level location of $agg$ (e.g. B unmapped and B1 → B); computed by the location derivation (`Derivation.flags.f6`) |
| All | `pipeline.py`, `analyse_visits` | `VisitAnalysis`: derives $\vmax$ and runs `analyse_visit_set` on it (properties, excursions, shifts, dwell times and time spent at locations, waiting times, RQ-H1) |

Column names are in `columns.py`.
All functions take and return polars frames, eager or lazy alike; nothing iterates over rows.
Complexity: sorting is $O(N \log N)$ for $N$ relations, every other step is linear; `visit_relations` is linear in the size of its result ($\sum_\nu \lvert\sigma\rvert$).

Decisions taken in the implementation (from the concept, listed for reference):
- Events with the same timestamp are ordered by AS4 (Nina, 2026-11-01): movements, then processing operations, then the rest, each group by event id; an event in $M \cap P$ counts as a movement. Timestamps are completion times.
- If no $P$ is given, $P = T$ (column `is_transformation`); $P$ is only used here for the AS4 order. Use the same $P$ for the waiting times.
- κ is always required (Nina, 2026-11-29; concept `Visits/Deriving Visits.md`): `kappa=None` or a negative κ raises a `ValueError` (`maximal.add_kappa`, so also `derive_maximal_visits`, `pipeline.analyse_visits` and `visit_mapping.pipeline.derive_mapping_set`).
- DD-V1: κ limits the size $|\xi|_\kappa$ of an excursion: by default its number of events, with `count_timestamps=True` the number of distinct timestamps of its events (simultaneous events count once). With `ignore_vehicles`, only the timestamps of the events not on vehicles count. $\kappa(\bot) = 0$ behaves the same in both modes: a ⊥ relation always cuts.
- The duration limit $\Delta_{max}$ is optional and only an additional limit to κ, never instead of it (visit condition 3); it is only checked at $hl \in HL$. The duration of an excursion $\xi = \sigma[a:b]$ is $\Delta(\xi) = time(\sigma[b+1]) - time(\sigma[a])$ (`gap_duration`).
- DD-V2: with `ignore_vehicles`, relations on a vehicle are left out of the gaps, so a vehicle trip does not use up the tolerance; visits to ⊥ are not affected.
- $agg$ may be partial and is completed by the identity (note, section "implementation"); a resulting name clash is a flag, not a blocking error.

## 3. Example

Running example (Level 3, $\kappa_{max} = 2$, $V = \{T\}$): the maximal visits are $m_1$ to $m_{11}$ of the note (14, 13, 11 visits for κ = 0, 1, 2, including the ⊥ visit of c5).
With `ignore_vehicles=True` and κ = 1, c1's visit to A stays e3–e11 (the excursion ⟨e7 at B1, e8 on T⟩ counts 1), while by default it is cut into e3–e5 and e9–e11.

Edge-case example `data/visits_example/` (generated by `make_visits_example.py`, $\kappa_{max} = 1$, crane C1 mapped into A, truck T unmapped, both vehicles, storage units S1, S2 in A and B2 in B): eight handling units h1 to h8; for the visits, ⊥ visits (h3), cuts by κ (h4, h1), vehicles and the tolerance (h1) and events with the same timestamp ordered by AS4 (h7) matter.
`notebooks/visits.ipynb`, section 5, goes through these cases.

## 4. Filtering

None (not on a page yet).

## 5. Settings

- `kappa`: $\kappa_{max} \geq 0$, the tolerance of every high-level location (default 0); always required (`None` raises a `ValueError`).
- `count_timestamps` (DD-V1, default `False`): `True` = κ counts the distinct timestamps of an excursion's events instead of its events.
  Example (`test_visits.py`, `_simultaneous_example`): h at A1 (1:00), B1 and B2 (both 2:00), T (3:00), A1 (4:00); with κ = 2 the event mode (3 events) cuts the visit to A, the timestamp mode (2 timestamps) keeps it; with κ = 1 and `ignore_vehicles` the timestamp mode counts 1 and keeps it.
- `max_excursion_duration` ($\Delta_{max}$, a `timedelta`, default `None` = off): maximum duration of an excursion at $hl \in HL$, from its first event until the first event back at $hl$; only in addition to `kappa`.
  Example (concept's extended running example, `data/mapping_example`, κ = 3, $\Delta_{max}$ = 2 h): c6's (b6) visit to A e26–e30 splits into e26 and e30, c1's (b1) visit to T e8–e14 into e8 and e13–e14; all other maximal visits stay (`test_visit_mapping.py`).
- `ignore_vehicles` (DD-V2, default `False`): see section 2.
- `agg`, `vehicles`: the location context; until they are inputs of the tool, read with `context.location_context` from a table (e.g. `data/running_example/inputs/locations.csv`).
- `processing`: $P$ as event ids; default $T$; only for the AS4 order.

## 6. Where it lives in the code

See the table in section 2; every function has a docstring with its parameters and return value.
`visit_files.py`: `save_visits(visits, folder, level, kappa)` and `load_visits(folder, level, kappa)` write and read the core visit columns as `maximal_visits_level_{k}_kappa_{κ}.csv`; the notebook writes `data/running_example/derived/maximal_visits_level_3_kappa_2.csv`.

## 7. How to change it

- **A tolerance per high-level location**: change `maximal.add_kappa` only (e.g. join κ from a table with one row per $hl$); everything after it reads the column `kappa`.
- **Another rule for new visits** (e.g. another limit on excursions): add its measure in `maximal.add_gap_measures` and its condition to the `starts` expression in `maximal.add_visit_ids`.
- **Another size of an excursion** (besides events and timestamps): add a mode to `maximal.add_gaps`; the comparison with κ in `add_visit_ids` stays.
- **Conditions on the visit itself** (DD-V4): would need a cutting rule (e.g. greedy from the start of the visit) applied after `maximal_visits`; the result is no longer maximal in the sense of the note.
- **Another tie-break for equal timestamps** (e.g. processing operations before movements): change `order.tie_rank` only; trace positions, visits, shifts, waiting times and the trace figure follow.
- After a change: run `uv run pytest`, re-run `notebooks/visits.ipynb`, `notebooks/shifts.ipynb` and `notebooks/waiting_times.ipynb`, and adapt `tests/test_visits.py` where expected values change.

## 8. Alternatives

- **A separate limit on the timestamps** (`max_timestamps`, on top of κ): dropped on 2026-11-29 in favour of the switch `count_timestamps` (κ counts either events or timestamps).
- **Enumerating infixes** and checking the visit conditions: at least quadratic per trace; the gap rule gives the same visits in one pass (note, "Why this always gives us maximal visits").
- **Joining visits and relations on hu and filtering by position** for `visit_relations`: simpler but quadratic for long traces; expanding the positions is linear.
- **Excursion duration from the last event at $hl$** (instead of from the first event of the excursion): would also count the time before leaving; the note defines it from the first event of the excursion.
