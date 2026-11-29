"""Visits (`overview/concepts/Visits/Deriving Visits.md` and `Visit mapping.md`). Not used by any page yet.

- `context.py`: location context (agg, V, W) and the high-level location of every relation.
- `order.py`: the order of events with the same timestamp (AS4).
- `sequence.py`: general helpers for positions, runs and intervals in sequences (used everywhere below).
- `maximal.py`: maximal visits, the visits table of any visit set (`visit_table`), visit relations.
- `excursions.py`: excursions of any visits.
- `properties.py`: properties of visits and of visit sets (kinds, trivial, contained, overlapping, disjoint,
  covering) and the RQ-H1 check.
- `dwell.py`: dwell times and the time spent at locations.
- `shifts.py`: stops, transfers and the three transfer categories (stay, internal shift, external shift).
- `pipeline.py`: everything in one call, for any visit set (`analyse_visit_set`) or V_max (`analyse_visits`).
- `visit_files.py`: save and load maximal visits.
- `trace_figure.py`: draft figure of object traces with visits.
Waiting times are in the package `waiting_times` (with or without visits), disjoint mapping sets in `visit_mapping`.
The set metrics, the visit overview, the time inside / outside hl and the four transfer categories of the
earlier concept are archived (`archive/README.md`).
Documented in `docs/resources/visits.md`, `visit-properties.md`, `shifts.md` and `trace-figure.md`.
"""
