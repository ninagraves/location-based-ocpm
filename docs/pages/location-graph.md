# Locations and visits on the DFG page (former page "Location graph")

Status: **draft** (2026-11-29), built from Nina's sketch `overview/concepts/General/Location Graph.md`; formalised with a worked example in `claude_notes/location-graph.md` (outside this repo), which also lists the open decisions D1 to D5.
On 2026-11-29 Nina decided to merge the page "Location graph" into the page "Directly-follows graph": its graph is the DFG page's **Nodes: Visits**, and a click on a location in any location graph (Locations, High-level locations, Visits) shows the panels below.
The node switch, the location runs and the node texts are documented in `directly-follows-graph.md`, section 0.
Everything here needs the visits of the settings bar (`settings-bar.md`, section "Visits"); while they are computed in the background the page says so and waits without blocking the rest.

## Page structure
1. **Graph** (Nodes: Visits): toolbar (with the switch *Unlocated*: drop HUs | project | ⊥), graph and sidebar "Discovery Settings" (`DfgWorkbench`). One node per location of V_map; the list of the sidebar selects locations. Above the graph: handling units shown and left out.
2. A **click on a location** selects it (pink outline; a second click unselects it; one selection per node kind). Below the graph then (`LocationInspector`):
   - **Visits to h**: a second DFG workbench, of the visits to h (one object per visit, "c1 · v1"), with the switches *Nodes: Activities | Low-level locations* and *Include excursions* (default off).
   - **Profile of h**: key numbers and twelve charts, two per row.
   - **Example visits to h** (below the profile since 2026-11-30): the most frequent visit variants, each shown by one visit, as location traces or as chevrons with activities and objects.
   In the location graphs of runs (Nodes: Locations, High-level locations) a location has visits only if it is at the level of the visits (settings bar, row "Visits": ℓ and the high-level function); otherwise the panels say so.

## 1. What the graph shows
Steps (`claude_notes/location-graph.md`, sections 1 to 5):
1. Visit-location sequence $vls(hu) = \langle hl(\nu_1), \dots, hl(\nu_r) \rangle$ of V_map: one entry per visit.
2. Unlocated relations: *drop* every handling unit with a relation at ⊥ (default), *project* the sequences on the located visits, or keep ⊥ as a node.
3. to 5. As on the DFG page: projection on the selected locations (default selection: `directly-follows-graph.md`, section 0: no vehicle-only locations, processing and transforming ones first), variant threshold (default 80 %), arcs with Arcs (projection) and Arcs (display) applied in the browser.
The nodes show the medians of their visits (duration, events, internal / external shifts) and are coloured by the median duration by default (`directly-follows-graph.md`, section 0).

Example (defaults): vls(c1) = ⟨A, T⟩, vls(c2) = ⟨A, B⟩, vls(c3) = ⟨T, B⟩, vls(c4) = ⟨B⟩, vls(s1) = ⟨A⟩; c5 (⟨⊥⟩) is left out with *drop*.
T is vehicle-only (both its visits are on the truck), so A and B are selected by default.
coil arcs at 100 % variants with T selected: ▶ → A 2, ▶ → T 1, ▶ → B 1, A → T 1, A → B 1, T → B 1, T → ■ 1, B → ■ 3.

## 2. Visits to the selected location
Every visit ν of V_map at h is an object of its handling unit's type, with the events of its relations as trace.
- *Nodes*: *Activities* (default) or *Low-level locations*: one node per location ℓ, consecutive relations of a visit at the same location forming one occurrence (location runs inside the visit, `location_runs` with the visit as object).
- *Include excursions* off: the excursions and the relation right after each excursion (the event moving the handling unit back into h) are removed first. On: the whole visits; every node gets the share of its relations that are not at h (`external_shares`), and the nodes are shaded pink by it (white 0 %, full pink 100 %; `lib/nodeDecoration.ts`, default colouring when some share is above 0).
- Objects of other types involved in the visits' events appear as circles on the nodes, as on the DFG page (`other_objects`: from the log's e2o).
Example (h = A): c1 · v1 = ⟨e3, e4, e5, e7, e8, e9, e11⟩ with excursions, ⟨e3, e4, e5, e11⟩ without; with Low-level locations and excursions: A1 (e3, e4), A2 (e5), B1 (e7), T (e8), A2 (e9, e11), where B1 and T are outside A (share 100 %).
All settings of the DFG page apply, including the event categories (Activities only).

## 3. Example visits
Below the profile (Nina, 2026-11-30; before: "Example traces" above the profile, with whole object traces, chosen handling units and visit bars). Only traces of visits, never whole object traces.
- **Variants**: a visit variant is the sequence of activities of the visit's relations, excursions included, in trace order (`example_visits.visit_variants`). The page shows the 5 most frequent variants (menu: top 5, 10 or 20), each by its earliest visit (first entry time, then handling unit). Row name: rank, visits with this variant and their share of all visits to h, e.g. "#1 · 312 visits (23 %)"; below it the visit shown ("c1 · v2", the second visit of c1).
- **Locations** (default view): the visit's relations, a marker per relation at ℓ coloured by location (open circles: vehicles, diamonds: storage units, stars: processing operations), the high-level ribbon below, axis *trace position*, *event order* or *time* (`variant_locations_figure`, the trace figure of `docs/resources/trace-figure.md` without visit bars, since each row is one visit).
- **Activities and objects**: the visit's events as chevrons with their id and activity, the other objects of each event as small circles in the colour of their object type, the event category chips and "Align shared events" as in the object traces of the instance page (`variant_object_traces`, built on `instances.traces.object_traces`). The row's own handling unit is not among the circles; other handling units are.
- The same panel is on the Visits page, for all locations or one (`visits.md`).

Example (extended running example e1–e41, κ_max = 2, S1, h = A): 8 visits in 8 variants, each once; "#2 · 1 visit (12 %)" is s1 · v1 = ⟨cast slab, inspect slab, roll⟩ (e1–e3), its chevron *roll* (e3) has the circles c1 and c2. On the running example of the tests (e1–e17): c1 · v1, c2 · v1 and s1 · v1 (3 variants); c1's row has e7 at B1 and e8 at T in the colours of B1 and T.

## 4. Profile
All visits of V_map to h: independent of the variants and of the activities or locations selected above (Nina, 2026-11-29).
Key numbers (visits, handling units, interrupted visits, excursions, internal / external shifts, native share, median and mean duration) and the charts *Excursions per visit*, *Shifts per visit*, *Visit durations*, *Visits per handling unit* (per object type), *Entries and exits* (previous and next visit), *Time on excursions*, *Excursion targets* (all / without vehicles), *Handling units present* (occupancy over time), *Activities during visits* (processing operations in pink), and since 2026-11-29 *Events per visit*, *Trace lengths* (length of the whole object traces of the visiting handling units, with the medians of relations, visits and visits here in the axis title) and *Most frequent variants* (the visit-location sequences of the visiting handling units, top 10, per object type).
**Colour by** (Nina, 2026-11-29: a second dimension where sensible): *Excursions per visit*, *Visit durations*, *Time on excursions* and *Events per visit* have a menu at their top left: nothing (default), object type, with / without excursions (not for the excursion charts), vehicle-only or not, with / without processing at h (`COLOUR_OPTIONS`, `visit_groups`, `coloured_figure`: one stacked trace per value, the menu switches their visibility in the browser). *Trace lengths* by object type; *Visits per handling unit* and *Most frequent variants* are always by object type; the others already have two colours (shifts, entries / exits, targets) or none would help (occupancy, activities).
Every chart can be saved as PNG or SVG with the buttons at its top right (Plotly's mode bar, always shown).
Definitions and the values for A: `claude_notes/location-graph.md`, section 7.
Rankings show the top 10, without an "other" bar.

## 5. Code
- Backend (`backend-modules/location-ocpm/src/ocelescope_module_location_based_ocpm/`):
  - `location_graph/sequences.py`: `Unlocated`, `visit_location_sequences(visits, relations, unlocated)` → `LocationSequences(steps, dropped)`, `visit_occurrences` (kinds and statistics of the visits, `dfg/location_nodes.py`), `location_graph_frames(sequences, occurrences)` (a `dfg.graph.LogFrames` with one synthetic event per visit).
  - `location_graph/visit_dfg.py`: `visit_relations_at(resolved, high_level, include_excursions)`, `visit_dfg_frames(derivation, rows, nodes, log_e2o)`, `visit_numbers`, `other_objects`, `external_shares`.
  - `location_graph/example_visits.py`: `visit_variants` (→ `VisitVariants`), `variant_label`, `variant_locations_figure`, `variant_object_traces`; `DEFAULT_VARIANTS` = 5, `MAX_VARIANTS` = 20.
  - `location_graph/profile.py`: one data and one figure function per chart (table in the module docstring), `key_numbers`, `COLOUR_OPTIONS`, `visit_groups`, `coloured_figure`, `colour_menu`, `location_profile`.
  - `location_graph_routes.py`: `POST /{ocel_id}/location-graph` (`LocationGraphRequest` = `DfgRequest` + `unlocated` → `LocationGraph`), `POST /{ocel_id}/location-graph/visits` (`VisitDfgRequest` + `high_level`, `include_excursions`, `nodes` → `VisitDfg`), `POST /{ocel_id}/location-graph/example-visits` (`ExampleVisitsRequest(high_level, all_locations, view, axis, excluded_categories, variants)` → `ExampleVisits(variants, n_visits, n_variants, figure | traces + categories, notes)`; variants, event categories and object frames cached per visit key), `POST /{ocel_id}/location-graph/profile` (`LocationProfile`); caches per visit key with `dfg_routes._cached`.
- Frontend (`frontend-modules/location-ocpm/src/`): `components/LocationInspector.tsx` (`VisitsGraph`, `LocationInspector`, `VisitDfgPanel`, `LocationProfilePanel`, `WhenVisitsReady`), `components/ExampleVisits.tsx` (`ExampleVisits`, also on the Visits page), `components/ObjectTracesChart.tsx` (`TracesView`: the chevron rows, shared with the instance page), `routes/DirectlyFollowsGraph.tsx` (`DfgPage`: node switch and selection, page state `dfg.selected.<log>`), `components/DfgWorkbench.tsx`, `components/DfgGraph.tsx` (`onSelectActivity`, `selectedActivity`).
- Tests: `tests/test_location_graph.py`.

## 6. How to change
- Another treatment of unlocated relations: a value of `Unlocated` and a branch in `visit_location_sequences`; the control in `VisitsGraph`.
- Variants before the projection (decision D1): `dfg/graph.included_traces` (shared with the DFG page, so add a switch rather than changing the order for both).
- A new profile chart: a data and a figure function in `profile.py`, an entry in `location_profile`; the page shows every chart it gets. A "colour by" menu: build the figure with `coloured_figure` on `visit_groups`; a new dimension: a column in `visit_groups` and an entry in `COLOUR_OPTIONS`.
- Another variant definition (e.g. the sequence of low-level locations instead of activities): the list built in `visit_variants` (column `activities`, joined into `_key`).
- Another visit per variant (e.g. the longest instead of the earliest): the sort before the `group_by` in `visit_variants`.

## 7. Alternatives considered
- A separate graph pipeline for locations: the DFG page's pipeline already has variants, projection, arc filters, layout and downloads; synthetic events per visit reuse all of it.
- Profile charts drawn in the browser: Plotly figures from the backend are the same in the notebooks; the "colour by" menus are Plotly dropdowns, so they also work in the notebooks and in saved HTML.
- A page of its own for the location graph (until 2026-11-29): merged into the DFG page by Nina, so that one page switches between activities, locations and visits.
